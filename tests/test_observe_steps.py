"""Rules 1, 8 and 14: one trace per request, failed steps, and the caller's attributes."""

import threading
from collections.abc import Generator

import pytest
from opentelemetry.trace import INVALID_SPAN

from llm_observability.observe_steps import Observability, RequestHandle
from tests.recording_store import (
    STEP_ATTRIBUTES,
    Recording,
    parent_span_id,
    start_recording,
)


def run_one_request(observability: Observability, label: str) -> None:
    """A request with a retrieval, a tool call under it, and a model call."""
    with observability.request(f"request {label}"):
        with (
            observability.retrieval(f"search {label}"),
            observability.tool_call(f"lookup_{label}"),
        ):
            pass
        with observability.model_call(provider="made-up", model=f"model-{label}"):
            pass


def test_each_step_has_the_request_trace_and_the_step_it_was_opened_under(
    recording: Recording,
) -> None:
    run_one_request(recording.observability, "a")
    request = recording.span("request a")
    search = recording.span("search a")
    lookup = recording.span("execute_tool lookup_a")
    model = recording.span("chat model-a")
    assert request.parent is None
    trace_id = request.context.trace_id
    assert {s.context.trace_id for s in (search, lookup, model)} == {trace_id}
    assert parent_span_id(search) == request.context.span_id
    assert parent_span_id(lookup) == search.context.span_id
    assert parent_span_id(model) == request.context.span_id


def test_requests_running_at_the_same_time_keep_their_own_traces(
    recording: Recording,
) -> None:
    labels = [f"t{n}" for n in range(4)]
    inside = threading.Barrier(len(labels), timeout=10)

    def run(label: str) -> None:
        with recording.observability.request(f"request {label}"):
            inside.wait()  # every request is open before any step is
            with recording.observability.tool_call(f"lookup_{label}"):
                inside.wait()

    threads = [threading.Thread(target=run, args=(label,)) for label in labels]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    for label in labels:
        request = recording.span(f"request {label}")
        lookup = recording.span(f"execute_tool lookup_{label}")
        assert lookup.context.trace_id == request.context.trace_id
        assert parent_span_id(lookup) == request.context.span_id
    assert len({recording.span(f"request {lb}").context.trace_id for lb in labels}) == 4


def test_the_handles_name_the_trace_and_the_request_span(recording: Recording) -> None:
    with (
        recording.observability.request("ask") as request,
        recording.observability.tool_call("lookup") as lookup,
    ):
        pass
    span = recording.span("ask")
    assert request.trace_id == lookup.trace_id == format(span.context.trace_id, "032x")
    assert request.request_ref is not None
    assert request.request_ref.trace_id == request.trace_id
    assert request.request_ref.span_id == format(span.context.span_id, "016x")


class OrderNotFound(Exception):
    pass


def test_an_exception_leaving_a_step_fails_it_and_reaches_the_caller_unchanged(
    recording: Recording,
) -> None:
    raised = OrderNotFound("order A-9999 for jane@example.com")
    with (
        pytest.raises(OrderNotFound) as caught,
        recording.observability.request("ask"),
        recording.observability.tool_call("lookup"),
    ):
        raise raised
    assert caught.value is raised
    for name in ("execute_tool lookup", "ask"):
        span = recording.span(name)
        assert span.status.is_ok is False
        assert span.status.description is None
        assert span.attributes["error.type"] == "OrderNotFound"
        assert span.events == ()


def test_a_step_is_not_failed_by_an_exception_caught_inside_it(
    recording: Recording,
) -> None:
    with recording.observability.request("ask"):
        try:
            with recording.observability.tool_call("lookup"):
                raise OrderNotFound("A-9999")
        except OrderNotFound:
            pass
    assert recording.span("ask").status.is_unset
    assert "error.type" not in recording.span("ask").attributes
    assert recording.span("execute_tool lookup").status.is_ok is False


def test_caller_attributes_are_on_the_request_span_only(recording: Recording) -> None:
    given = {"customer.id": "c-17", "plan.paid": True, "seats": 3, "score": 0.5}
    with recording.observability.request("ask", attributes=given):
        run_one_request(recording.observability, "inner")
    request = recording.span("ask")
    assert {key: request.attributes[key] for key in given} == given
    for span in recording.spans():
        if span.name != "ask":
            assert not set(given) & set(span.attributes), span.name


def test_model_and_tool_spans_carry_the_genai_names(recording: Recording) -> None:
    run_one_request(recording.observability, "a")
    model = recording.span("chat model-a").attributes
    tool = recording.span("execute_tool lookup_a").attributes
    assert model["gen_ai.operation.name"] == "chat"
    assert model["gen_ai.provider.name"] == "made-up"
    assert model["gen_ai.request.model"] == "model-a"
    assert tool["gen_ai.operation.name"] == "execute_tool"
    assert tool["gen_ai.tool.name"] == "lookup_a"


def test_a_step_closed_by_a_cancellation_is_not_failed(recording: Recording) -> None:
    def streamed_answer() -> Generator[str]:
        with recording.observability.request("streamed"):
            yield "first part"
            yield "second part"

    stream = streamed_answer()
    next(stream)
    stream.close()  # the client went away; GeneratorExit leaves the step
    span = recording.span("streamed")
    assert span.status.is_unset
    assert "error.type" not in span.attributes


def test_caller_attributes_do_not_replace_the_library_or_store_names(
    recording: Recording,
) -> None:
    given = {"llm_observability.step": "made-up", "made_up.kind": "made-up"}
    with recording.observability.request("ask", attributes=given):
        pass
    attributes = recording.span("ask").attributes
    assert attributes["llm_observability.step"] == "request"
    assert attributes["made_up.kind"] == "REQUEST_KIND"


def test_a_span_that_records_nothing_gives_no_trace_id_and_no_reference() -> None:
    handle = RequestHandle(INVALID_SPAN)
    assert handle.trace_id is None
    assert handle.request_ref is None


def test_store_attributes_do_not_replace_the_model_or_tool_names() -> None:
    clashing = {
        "gen_ai.operation.name": "from-the-store",
        "gen_ai.provider.name": "from-the-store",
        "gen_ai.request.model": "from-the-store",
        "gen_ai.tool.name": "from-the-store",
        "llm_observability.step": "from-the-store",
    }
    step_attributes = {
        step: {**given, **clashing} for step, given in STEP_ATTRIBUTES.items()
    }
    recording = start_recording(step_attributes=step_attributes)
    run_one_request(recording.observability, "a")
    model = recording.span("chat model-a").attributes
    tool = recording.span("execute_tool lookup_a").attributes
    assert model["gen_ai.operation.name"] == "chat"
    assert model["gen_ai.provider.name"] == "made-up"
    assert model["gen_ai.request.model"] == "model-a"
    assert model["llm_observability.step"] == "model_call"
    assert tool["gen_ai.operation.name"] == "execute_tool"
    assert tool["gen_ai.tool.name"] == "lookup_a"
    assert tool["llm_observability.step"] == "tool_call"
    assert model["made_up.kind"] == "MODEL_KIND"
    recording.observability.shutdown()


def test_a_request_inside_a_span_of_other_code_starts_its_own_trace(
    recording: Recording,
) -> None:
    other_tracer = recording.observability.tracer_provider.get_tracer("other")
    with other_tracer.start_as_current_span("other code"):
        with recording.observability.request("first"):
            pass
        with recording.observability.request("second"):
            pass
    other = recording.span("other code")
    first = recording.span("first")
    second = recording.span("second")
    assert first.parent is None and second.parent is None
    trace_ids = {s.context.trace_id for s in (other, first, second)}
    assert len(trace_ids) == 3


def test_recording_turned_off_by_opentelemetry_leaves_the_helpers_working(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OTEL_SDK_DISABLED", "true")
    recording = start_recording()
    with (
        recording.observability.request("ask") as request,
        recording.observability.tool_call("lookup") as lookup,
    ):
        pass
    assert request.trace_id is None and request.request_ref is None
    assert lookup.trace_id is None
    assert recording.spans() == []
    recording.observability.shutdown()

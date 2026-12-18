"""Rules 2, 3 and 4: a trace that crosses to another service through its headers."""

import pytest
from opentelemetry import baggage, context

from tests.recording_store import Recording, parent_span_id

CALLER_TRACE = "4bf92f3577b34da6a3ce929d0e0e4736"
CALLER_SPAN = "00f067aa0ba902b7"


def traceparent(flags: str = "01") -> str:
    return f"00-{CALLER_TRACE}-{CALLER_SPAN}-{flags}"


def is_sampled(header: str) -> bool:
    """Whether a traceparent's flags have the sampled bit set."""
    return int(header.rsplit("-", 1)[1], 16) & 1 == 1


@pytest.mark.parametrize("header_name", ["traceparent", "Traceparent", "TRACEPARENT"])
def test_a_valid_traceparent_in_any_case_continues_the_caller_trace(
    recording: Recording, header_name: str
) -> None:
    headers = {header_name: traceparent(), "Content-Type": "application/json"}
    with (
        recording.observability.request("ask", incoming_headers=headers) as request,
        recording.observability.tool_call("lookup"),
    ):
        pass
    span = recording.span("ask")
    assert request.trace_id == CALLER_TRACE
    assert format(span.context.trace_id, "032x") == CALLER_TRACE
    assert parent_span_id(span) == int(CALLER_SPAN, 16)
    lookup = recording.span("execute_tool lookup")
    assert parent_span_id(lookup) == span.context.span_id


@pytest.mark.parametrize(
    "headers",
    [
        None,
        {},
        {"traceparent": "not a header"},
        {"traceparent": f"00-{'0' * 32}-{CALLER_SPAN}-01"},
        {"traceparent": f"00-{CALLER_TRACE}-{'0' * 16}-01"},
        {"traceparent": f"00-{CALLER_TRACE[:-1]}-{CALLER_SPAN}-01"},
        {"traceparent": traceparent().encode()},
    ],
)
def test_a_missing_or_malformed_header_starts_a_new_trace(
    recording: Recording, headers: dict[str, str] | None
) -> None:
    with recording.observability.request("ask", incoming_headers=headers) as request:
        pass
    span = recording.span("ask")
    assert span.parent is None
    assert request.trace_id is not None and request.trace_id != CALLER_TRACE


def test_a_request_the_caller_did_not_sample_is_still_recorded(
    recording: Recording,
) -> None:
    headers = {"traceparent": traceparent(flags="00")}
    with recording.observability.request("ask", incoming_headers=headers):
        outgoing = recording.observability.outgoing_headers()
    span = recording.span("ask")
    assert format(span.context.trace_id, "032x") == CALLER_TRACE
    assert is_sampled(outgoing["traceparent"])


def test_outgoing_headers_name_the_current_span(recording: Recording) -> None:
    with recording.observability.request("ask"), recording.observability.tool_call("x"):
        outgoing = recording.observability.outgoing_headers()
    lookup = recording.span("execute_tool x")
    trace_id = format(lookup.context.trace_id, "032x")
    span_id = format(lookup.context.span_id, "016x")
    assert set(outgoing) == {"traceparent"}
    assert outgoing["traceparent"].startswith(f"00-{trace_id}-{span_id}-")
    assert is_sampled(outgoing["traceparent"])


def test_outgoing_headers_are_empty_outside_any_span(recording: Recording) -> None:
    assert recording.observability.outgoing_headers() == {}


def test_baggage_is_neither_read_nor_written(recording: Recording) -> None:
    incoming = {"traceparent": traceparent(), "baggage": "customer.email=jane%40shop"}
    token = context.attach(baggage.set_baggage("customer.id", "c-17"))
    try:
        with recording.observability.request("ask", incoming_headers=incoming):
            assert baggage.get_baggage("customer.email") is None
            outgoing = recording.observability.outgoing_headers()
    finally:
        context.detach(token)
    assert set(outgoing) == {"traceparent"}


def test_tracestate_goes_through_with_the_trace(recording: Recording) -> None:
    incoming = {"traceparent": traceparent(), "TraceState": "shop=abc"}
    with recording.observability.request("ask", incoming_headers=incoming):
        outgoing = recording.observability.outgoing_headers()
    assert outgoing["tracestate"] == "shop=abc"

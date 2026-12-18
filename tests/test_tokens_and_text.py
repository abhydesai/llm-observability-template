"""Rules 9 to 12 and 15: token counts, and text only through capture and redaction."""

import json
import logging
from collections.abc import Iterator
from typing import cast

import pytest
from opentelemetry.sdk.trace import ReadableSpan

from llm_observability.capture_content import Redactor
from llm_observability.observability_settings import ObservabilitySettings
from tests.recording_store import Recording, start_recording

MARKER = "jane@example.com"
STORE_KEY = "store-key-made-up-1234"


class OrderNotFound(Exception):
    pass


class RecordingFactory:
    """Makes recordings with the store key set, and shuts each down after the test."""

    def __init__(self) -> None:
        self.made: list[Recording] = []

    def __call__(self, *, capture_content: bool, redact: Redactor) -> Recording:
        settings = ObservabilitySettings(
            project_name="the-project",
            store_api_key=STORE_KEY,
            capture_content=capture_content,
        )
        self.made.append(start_recording(settings=settings, redact=redact))
        return self.made[-1]


@pytest.fixture
def recording_with() -> Iterator[RecordingFactory]:
    factory = RecordingFactory()
    yield factory
    for recording in factory.made:
        recording.observability.shutdown()


def run_a_request_with_text(recording: Recording) -> None:
    """A model call with the marker in its prompt and reply, then a step that fails."""
    observability = recording.observability
    with observability.request("ask"):
        with observability.model_call(provider="made-up", model="model-a") as call:
            call.record_prompt(
                [
                    {"role": "system", "content": "Answer the customer."},
                    {"role": "user", "content": f"I am {MARKER}, where is A-1003?"},
                ]
            )
            call.record_reply(
                f"Hello {MARKER}, it ships today.",
                model="model-a-2026",
                input_tokens=31,
                output_tokens=9,
            )
        with pytest.raises(OrderNotFound), observability.tool_call("lookup"):
            raise OrderNotFound(f"no order A-9999 for {MARKER}")


def every_text_in(span: ReadableSpan) -> str:
    """The span's name, attributes, events and status, as one string to search."""
    parts = [span.name, str(dict(span.attributes or {})), str(span.status.description)]
    for event in span.events:
        parts += [event.name, str(dict(event.attributes or {}))]
    return "\n".join(parts)


def masked(text: str) -> str:
    return text.replace(MARKER, "[email]")


def test_token_counts_and_the_model_name_are_recorded_as_given_with_capture_off(
    recording_with: RecordingFactory,
) -> None:
    recording = recording_with(capture_content=False, redact=masked)
    run_a_request_with_text(recording)
    model = recording.span("chat model-a").attributes
    assert model["gen_ai.response.model"] == "model-a-2026"
    assert model["gen_ai.usage.input_tokens"] == 31
    assert model["gen_ai.usage.output_tokens"] == 9
    for span in recording.spans():
        assert not any("cost" in name for name in span.attributes), span.name


def test_a_missing_count_or_model_name_is_absent_and_not_zero(
    recording: Recording,
) -> None:
    with recording.observability.model_call(provider="made-up", model="m") as call:
        call.record_reply("fine", output_tokens=0)
    model = recording.span("chat m").attributes
    assert model["gen_ai.usage.output_tokens"] == 0
    assert "gen_ai.usage.input_tokens" not in model
    assert "gen_ai.response.model" not in model


def test_with_capture_off_no_prompt_reply_or_exception_text_reaches_any_span(
    recording_with: RecordingFactory,
) -> None:
    redacted: list[str] = []

    def redact(text: str) -> str:
        redacted.append(text)
        return text

    recording = recording_with(capture_content=False, redact=redact)
    run_a_request_with_text(recording)
    for span in recording.spans():
        assert MARKER not in every_text_in(span), span.name
        assert "gen_ai.input.messages" not in span.attributes
        assert "gen_ai.output.messages" not in span.attributes
    assert recording.span("execute_tool lookup").events == ()
    assert redacted == []


def test_with_capture_on_the_recorded_text_is_the_redaction_output(
    recording_with: RecordingFactory,
) -> None:
    recording = recording_with(capture_content=True, redact=masked)
    run_a_request_with_text(recording)
    for span in recording.spans():
        assert MARKER not in every_text_in(span), span.name
    model = recording.span("chat model-a").attributes
    assert json.loads(str(model["gen_ai.input.messages"])) == [
        {
            "role": "system",
            "parts": [{"type": "text", "content": "Answer the customer."}],
        },
        {
            "role": "user",
            "parts": [{"type": "text", "content": "I am [email], where is A-1003?"}],
        },
    ]
    assert json.loads(str(model["gen_ai.output.messages"])) == [
        {
            "role": "assistant",
            "parts": [{"type": "text", "content": "Hello [email], it ships today."}],
        }
    ]
    lookup = recording.span("execute_tool lookup")
    assert [event.name for event in lookup.events] == ["exception"]
    assert lookup.events[0].attributes == {
        "exception.message": "no order A-9999 for [email]"
    }
    assert "llm_observability.content_dropped" not in model
    assert model["gen_ai.response.model"] == "model-a-2026"
    assert model["gen_ai.usage.output_tokens"] == 9


class RedactionBroke(Exception):
    pass


def raise_with_the_text(text: str) -> str:
    raise RedactionBroke(f"could not redact {text}")


def return_no_string(text: str) -> str:
    return cast(str, None)  # a team's function gone wrong


@pytest.mark.parametrize(
    ("redact", "what_happened"),
    [(raise_with_the_text, "raised RedactionBroke"), (return_no_string, "NoneType")],
)
def test_a_failed_redaction_drops_the_text_marks_the_span_and_logs_no_text(
    redact: Redactor,
    what_happened: str,
    caplog: pytest.LogCaptureFixture,
    recording_with: RecordingFactory,
) -> None:
    recording = recording_with(capture_content=True, redact=redact)
    with caplog.at_level(logging.WARNING, logger="llm_observability"):
        run_a_request_with_text(recording)
    model = recording.span("chat model-a")
    lookup = recording.span("execute_tool lookup")
    for span in (model, lookup):
        assert span.attributes["llm_observability.content_dropped"] is True
        assert MARKER not in every_text_in(span)
    assert "gen_ai.input.messages" not in model.attributes
    assert "gen_ai.output.messages" not in model.attributes
    assert model.attributes["gen_ai.usage.input_tokens"] == 31
    assert lookup.attributes["error.type"] == "OrderNotFound"
    assert lookup.events == ()
    assert "llm_observability.content_dropped" not in recording.span("ask").attributes
    assert len(caplog.records) == 3  # the prompt, the reply, the exception's message
    for record in caplog.records:
        line = record.getMessage()
        assert what_happened in line
        assert MARKER not in line and "could not redact" not in line
        assert record.exc_info is None


def test_a_prompt_whose_later_message_fails_redaction_is_left_out_whole(
    recording_with: RecordingFactory,
) -> None:
    def fail_on_the_customer(text: str) -> str:
        if MARKER in text:
            raise RedactionBroke("no")
        return text

    recording = recording_with(capture_content=True, redact=fail_on_the_customer)
    run_a_request_with_text(recording)
    model = recording.span("chat model-a").attributes
    assert "gen_ai.input.messages" not in model
    assert model["llm_observability.content_dropped"] is True


class UnreadableMessage(Exception):
    def __str__(self) -> str:
        raise ValueError("the message cannot be read")


@pytest.mark.parametrize("capture_content", [False, True])
def test_an_exception_whose_message_cannot_be_read_still_reaches_the_caller(
    capture_content: bool, recording_with: RecordingFactory
) -> None:
    recording = recording_with(capture_content=capture_content, redact=masked)
    raised = UnreadableMessage()
    with (
        pytest.raises(UnreadableMessage) as caught,
        recording.observability.tool_call("lookup"),
    ):
        raise raised
    assert caught.value is raised
    lookup = recording.span("execute_tool lookup")
    assert lookup.attributes["error.type"] == "UnreadableMessage"
    assert lookup.events == ()
    dropped = lookup.attributes.get("llm_observability.content_dropped")
    assert dropped is (True if capture_content else None)


def test_no_span_holds_the_store_key(recording_with: RecordingFactory) -> None:
    recording = recording_with(capture_content=True, redact=masked)
    run_a_request_with_text(recording)
    with recording.observability.request("second"):
        pending = recording.observability.begin_wait("staff approval")
    recording.observability.finish_wait(pending)
    spans = recording.spans()
    assert len(spans) == 5  # ask, the model call, the lookup, second, the wait
    for span in spans:
        assert STORE_KEY not in every_text_in(span), span.name
        assert STORE_KEY not in str(dict(span.resource.attributes)), span.name

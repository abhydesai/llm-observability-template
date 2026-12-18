"""Rules 17, 21, 22 and 23, and rule 20 for feedback: recording what a person said."""

import json
from collections.abc import Callable

import httpx
import pytest

from llm_observability.create_observability import create_observability
from llm_observability.feedback import Feedback, RequestRef
from llm_observability.observability_settings import ObservabilitySettings
from llm_observability.phoenix_store import (
    FEEDBACK_TRIES,
    PhoenixFeedbackStore,
    phoenix_store,
)
from tests.recording_store import start_recording

STORE_KEY = "store-key-made-up-1234"
REQUEST = RequestRef(trace_id="a" * 32, span_id="b" * 16)
MARKER = "jane@example.com"


class PhoenixFeedbackStandIn:
    """Answers the feedback call with the given statuses in turn, then 200."""

    def __init__(self, *statuses: int) -> None:
        self.statuses = list(statuses)
        self.sent: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.sent.append(request)
        status = self.statuses.pop(0) if self.statuses else 200
        return httpx.Response(status, json={"data": []})


def masked(text: str) -> str:
    return text.replace(MARKER, "[email]")


def observability_on(
    phoenix: PhoenixFeedbackStandIn, *, store_api_key: str | None = None
) -> tuple[bool, list[httpx.Request]]:
    """Records one feedback through the Phoenix store; returns the result and the calls."""
    settings = ObservabilitySettings(
        project_name="shop",
        store_url="http://phoenix.test:6006",
        store_api_key=store_api_key,
    )
    store = phoenix_store(settings, transport=httpx.MockTransport(phoenix))
    observability = create_observability(settings, redact=masked, store=store)
    taken = observability.record_feedback(
        REQUEST, Feedback(rating="poor", correction=f"Mail {MARKER}", note="Too slow")
    )
    observability.shutdown()
    return taken, phoenix.sent


def test_feedback_is_one_annotation_on_the_request_span_with_no_score() -> None:
    taken, sent = observability_on(PhoenixFeedbackStandIn())
    assert taken is True
    [call] = sent
    assert call.method == "POST"
    assert str(call.url) == "http://phoenix.test:6006/v1/span_annotations?sync=true"
    assert json.loads(call.content) == {
        "data": [
            {
                "span_id": "b" * 16,
                "name": "human_feedback",
                "annotator_kind": "HUMAN",
                "result": {"label": "poor", "explanation": "Too slow"},
                "metadata": {"correction": "Mail [email]"},
            }
        ]
    }


@pytest.mark.parametrize(
    ("given", "sent"),
    [
        (Feedback(rating="good"), {"result": {"label": "good"}}),
        (Feedback(note="Too slow"), {"result": {"explanation": "Too slow"}}),
        (
            Feedback(correction="It ships Monday"),
            {"metadata": {"correction": "It ships Monday"}},
        ),
    ],
)
def test_feedback_with_some_fields_sends_only_those(
    given: Feedback, sent: dict[str, object]
) -> None:
    phoenix = PhoenixFeedbackStandIn()
    settings = ObservabilitySettings(project_name="shop")
    store = phoenix_store(settings, transport=httpx.MockTransport(phoenix))
    observability = create_observability(settings, redact=masked, store=store)
    assert observability.record_feedback(REQUEST, given) is True
    observability.shutdown()
    [item] = json.loads(phoenix.sent[0].content)["data"]
    common = {"span_id": "b" * 16, "name": "human_feedback", "annotator_kind": "HUMAN"}
    assert item == {**common, **sent}


@pytest.mark.parametrize("store_api_key", [STORE_KEY, None])
def test_feedback_sends_the_store_key_as_a_bearer_key_or_no_header(
    store_api_key: str | None,
) -> None:
    _, [call] = observability_on(PhoenixFeedbackStandIn(), store_api_key=store_api_key)
    expected = f"Bearer {store_api_key}" if store_api_key else None
    assert call.headers.get("Authorization") == expected


@pytest.mark.parametrize("capture_content", [False, True])
def test_the_correction_and_note_are_redacted_whatever_the_capture_setting(
    capture_content: bool,
) -> None:
    settings = ObservabilitySettings(project_name="shop", capture_content=capture_content)
    recording = start_recording(settings=settings, redact=masked)
    given = Feedback(rating="poor", correction=MARKER, note=f"n {MARKER}")
    assert recording.observability.record_feedback(REQUEST, given) is True
    assert recording.feedback.written == [
        (REQUEST, Feedback(rating="poor", correction="[email]", note="n [email]"))
    ]
    recording.observability.shutdown()


def fail_on_the_marker(text: str) -> str:
    if MARKER in text:
        raise ValueError(f"cannot redact {text}")
    return text


def test_a_text_redaction_fails_on_is_left_out_and_the_rest_is_sent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    recording = start_recording(redact=fail_on_the_marker)
    given = Feedback(rating="poor", correction=MARKER, note="Too slow")
    assert recording.observability.record_feedback(REQUEST, given) is True
    assert recording.feedback.written == [
        (REQUEST, Feedback(rating="poor", note="Too slow"))
    ]
    assert MARKER not in caplog.text and "cannot redact" not in caplog.text
    recording.observability.shutdown()


def test_with_nothing_left_after_redaction_no_call_is_made() -> None:
    recording = start_recording(redact=fail_on_the_marker)
    given = Feedback(correction=MARKER, note=f"n {MARKER}")
    assert recording.observability.record_feedback(REQUEST, given) is False
    assert recording.feedback.written == []
    recording.observability.shutdown()


@pytest.mark.parametrize(
    "request_ref",
    [
        None,
        RequestRef(trace_id="a" * 31, span_id="b" * 16),
        RequestRef(trace_id="A" * 32, span_id="b" * 16),
        RequestRef(trace_id="0" * 32, span_id="b" * 16),
        RequestRef(trace_id="a" * 32, span_id="not-hex-at-all!!"),
        RequestRef(trace_id="a" * 32, span_id="0" * 16),
    ],
)
def test_a_missing_or_malformed_reference_gives_false_and_no_call(
    request_ref: RequestRef | None,
) -> None:
    recording = start_recording()
    assert recording.observability.record_feedback(request_ref, Feedback("poor")) is False
    assert recording.feedback.written == []
    recording.observability.shutdown()


def raise_timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("timed out", request=request)


@pytest.mark.parametrize(
    "make_answer",
    [lambda: PhoenixFeedbackStandIn(500), lambda: PhoenixFeedbackStandIn(401)],
)
def test_a_store_error_gives_false_and_raises_nothing(
    make_answer: Callable[[], PhoenixFeedbackStandIn],
) -> None:
    store_answers_false(make_answer())


def test_a_timeout_gives_false_and_raises_nothing() -> None:
    store_answers_false(raise_timeout)


def store_answers_false(answer: Callable[[httpx.Request], httpx.Response]) -> None:
    settings = ObservabilitySettings(project_name="shop")
    store = phoenix_store(settings, transport=httpx.MockTransport(answer))
    observability = create_observability(settings, redact=masked, store=store)
    assert observability.record_feedback(REQUEST, Feedback("poor")) is False
    observability.shutdown()


def store_tried(phoenix: PhoenixFeedbackStandIn, pauses: list[float]) -> bool:
    store = PhoenixFeedbackStore(
        ObservabilitySettings(project_name="shop"),
        httpx.MockTransport(phoenix),
        sleep=pauses.append,
    )
    recording = start_recording(feedback_store=store)
    taken = recording.observability.record_feedback(REQUEST, Feedback("poor"))
    recording.observability.shutdown()
    return taken


def test_a_span_not_stored_yet_is_tried_again_until_phoenix_has_it() -> None:
    pauses: list[float] = []
    phoenix = PhoenixFeedbackStandIn(404, 404)
    assert store_tried(phoenix, pauses) is True
    assert len(phoenix.sent) == 3
    assert len(pauses) == 2


def test_after_the_last_try_a_span_not_stored_gives_false() -> None:
    pauses: list[float] = []
    phoenix = PhoenixFeedbackStandIn(*[404] * 50)
    assert store_tried(phoenix, pauses) is False
    assert len(phoenix.sent) == FEEDBACK_TRIES
    assert len(pauses) == FEEDBACK_TRIES - 1


def test_feedback_right_after_a_request_finds_its_span_already_sent() -> None:
    exported_span_ids: list[list[str]] = []

    class FeedbackAfterTheSpan:
        def write_feedback(self, request: RequestRef, feedback: Feedback) -> None:
            spans = recording.exporter.get_finished_spans()
            exported_span_ids.append([format(s.context.span_id, "016x") for s in spans])

    recording = start_recording(feedback_store=FeedbackAfterTheSpan())
    with recording.observability.request("ask") as handle:
        pass
    assert recording.observability.record_feedback(handle.request_ref, Feedback("poor"))
    assert handle.request_ref is not None
    assert exported_span_ids == [[handle.request_ref.span_id]]
    recording.observability.shutdown()


class RefusesAfterClose(httpx.MockTransport):
    """A transport that, like a pooled one, cannot send once it is closed."""

    closed = False

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        assert not self.closed, "the transport was closed"
        return super().handle_request(request)

    def close(self) -> None:
        self.closed = True


def test_one_store_sends_two_feedbacks_on_the_same_transport() -> None:
    phoenix = PhoenixFeedbackStandIn()
    store = PhoenixFeedbackStore(
        ObservabilitySettings(project_name="shop"), RefusesAfterClose(phoenix)
    )
    store.write_feedback(REQUEST, Feedback("poor"))
    store.write_feedback(REQUEST, Feedback("good"))
    assert len(phoenix.sent) == 2


def test_feedback_not_sent_does_not_wait_on_the_spans() -> None:
    recording = start_recording()
    flushes: list[bool] = []
    recording.observability.flush = lambda: flushes.append(True)  # type: ignore[method-assign]
    assert recording.observability.record_feedback(None, Feedback("poor")) is False
    assert recording.observability.record_feedback(REQUEST, Feedback()) is False
    assert flushes == []
    recording.observability.shutdown()

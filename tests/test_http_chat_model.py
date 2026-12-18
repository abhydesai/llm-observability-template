"""The HTTP model against a mock transport, and rule 15 for the model endpoint's key."""

import json

import httpx
import pytest

from llm_observability.observability_settings import ObservabilitySettings
from support_assistant.answer_support_question import answer_support_question
from support_assistant.chat_models import HttpChatModel
from tests.recording_store import Recording, start_recording

MODEL_KEY = "model-key-made-up-5678"
REPLY = {
    "model": "small-model-2026-01",
    "choices": [{"message": {"role": "assistant", "content": "It ships today."}}],
    "usage": {"prompt_tokens": 51, "completion_tokens": 7},
}


class EndpointStandIn:
    """Answers every call with one status and body, and keeps the calls."""

    def __init__(self, status: int = 200, body: dict | None = None) -> None:
        self.status = status
        self.body = REPLY if body is None else body
        self.sent: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.sent.append(request)
        return httpx.Response(self.status, json=self.body)


def model_on(endpoint: EndpointStandIn, api_key: str | None = MODEL_KEY) -> HttpChatModel:
    transport = httpx.MockTransport(endpoint)
    return HttpChatModel("http://models.test/", "small-model", api_key, transport)


def ask(recording: Recording, model: HttpChatModel) -> str:
    answer = answer_support_question(
        "Where is my order?", "A-1001", observability=recording.observability, model=model
    )
    return answer.text


def test_the_reply_text_model_name_and_usage_are_read() -> None:
    endpoint = EndpointStandIn()
    reply = model_on(endpoint).complete([{"role": "user", "content": "Where is it?"}])
    assert (reply.text, reply.model) == ("It ships today.", "small-model-2026-01")
    assert (reply.input_tokens, reply.output_tokens) == (51, 7)
    (sent,) = endpoint.sent
    assert sent.url == "http://models.test/v1/chat/completions"
    assert json.loads(sent.content) == {
        "model": "small-model",
        "messages": [{"role": "user", "content": "Where is it?"}],
    }
    assert sent.headers["Authorization"] == f"Bearer {MODEL_KEY}"


def test_with_no_key_no_authorization_header_is_sent() -> None:
    endpoint = EndpointStandIn()
    model_on(endpoint, api_key=None).complete([{"role": "user", "content": "Hi"}])
    assert "Authorization" not in endpoint.sent[0].headers


@pytest.mark.parametrize("usage", [None, {}, {"prompt_tokens": "51"}])
def test_a_reply_with_no_usage_gives_no_counts(usage: dict | None) -> None:
    body = {key: value for key, value in REPLY.items() if key != "usage"}
    if usage is not None:
        body["usage"] = usage
    reply = model_on(EndpointStandIn(body=body)).complete([])
    assert (reply.input_tokens, reply.output_tokens) == (None, None)


def test_a_reply_with_no_choices_raises() -> None:
    with pytest.raises(IndexError):
        model_on(EndpointStandIn(body={"choices": []})).complete([])


@pytest.mark.parametrize(
    ("message", "answer"),
    [
        (
            {"content": None, "refusal": "I can't help with that."},
            "I can't help with that.",
        ),
        ({"content": None}, ""),
    ],
)
def test_a_reply_with_no_text_keeps_its_token_counts(
    recording: Recording, message: dict, answer: str
) -> None:
    body = {**REPLY, "choices": [{"message": {"role": "assistant", **message}}]}
    assert ask(recording, model_on(EndpointStandIn(body=body))) == answer
    attributes = recording.span("chat small-model").attributes or {}
    assert attributes["gen_ai.usage.input_tokens"] == 51
    assert attributes["gen_ai.usage.output_tokens"] == 7


def test_an_error_status_raises_and_marks_the_model_span_failed(
    recording: Recording,
) -> None:
    with pytest.raises(httpx.HTTPStatusError):
        ask(recording, model_on(EndpointStandIn(status=500)))
    assert recording.span("chat small-model").status.is_ok is False


def test_the_trace_header_is_not_sent_to_the_model_endpoint(
    recording: Recording,
) -> None:
    endpoint = EndpointStandIn()
    assert ask(recording, model_on(endpoint)) == "It ships today."
    assert "traceparent" not in endpoint.sent[0].headers


def test_no_span_holds_the_model_endpoints_key() -> None:
    recording = start_recording(
        ObservabilitySettings(project_name="shop", capture_content=True)
    )
    ask(recording, model_on(EndpointStandIn()))
    with pytest.raises(httpx.HTTPStatusError):
        ask(recording, model_on(EndpointStandIn(status=401)))
    for span in recording.spans():
        recorded = [*(span.attributes or {}).values()]
        recorded += [
            value for event in span.events for value in (event.attributes or {}).values()
        ]
        assert not any(MODEL_KEY in str(value) for value in recorded), span.name
    recording.observability.shutdown()

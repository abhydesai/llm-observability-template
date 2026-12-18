"""The model the assistant calls: the swap point, a scripted model and an HTTP model."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

import httpx

from llm_observability.observe_steps import ChatMessage


@dataclass(frozen=True)
class ChatReply:
    """What a model returned, with the counts as the provider gave them."""

    text: str
    model: str | None
    input_tokens: int | None
    output_tokens: int | None


class ChatModel(Protocol):
    """A model in the chat format. `provider` and `model` name it on the model span."""

    provider: str
    model: str

    def complete(self, messages: Sequence[ChatMessage]) -> ChatReply: ...


@dataclass
class ScriptedChatModel:
    """Returns the same text and token counts for every prompt, and keeps each prompt."""

    text: str = "Thanks for writing. Here is what I found about your order."
    input_tokens: int = 120
    output_tokens: int = 24
    provider: str = "scripted"
    model: str = "scripted-model"

    def __post_init__(self) -> None:
        self.prompts: list[list[ChatMessage]] = []

    def complete(self, messages: Sequence[ChatMessage]) -> ChatReply:
        self.prompts.append(list(messages))
        return ChatReply(self.text, self.model, self.input_tokens, self.output_tokens)


MODEL_TIMEOUT_SECONDS = 60.0


class HttpChatModel:
    """Calls an endpoint in the OpenAI chat format, `POST /v1/chat/completions`.

    It sends no trace header, since the endpoint may belong to someone else.
    """

    # The span names OpenAI as the provider whichever service runs the endpoint;
    # Phoenix prices a call from `model`.
    provider = "openai"

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.model = model
        # The base is the address before /v1, as in https://api.openai.com; an endpoint
        # with another path layout is not covered.
        self._url = f"{base_url.rstrip('/')}/v1/chat/completions"
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = httpx.Client(transport=transport, timeout=MODEL_TIMEOUT_SECONDS)

    def complete(self, messages: Sequence[ChatMessage]) -> ChatReply:
        """Posts the prompt and reads the reply. An error status raises.

        The body is read as the OpenAI format gives it: a reply with no choices raises,
        a refusal's text stands for the missing text (else an empty one), and a count
        that is missing or not a whole number is left out. Other bodies are not meant
        to be covered.
        """
        body = {"model": self.model, "messages": list(messages)}
        response = self._client.post(self._url, json=body, headers=self._headers)
        response.raise_for_status()
        reply = response.json()
        usage = reply.get("usage") or {}
        message = reply["choices"][0]["message"]
        return ChatReply(
            text=text_or_refusal(message),
            model=reply.get("model"),
            input_tokens=count_or_none(usage.get("prompt_tokens")),
            output_tokens=count_or_none(usage.get("completion_tokens")),
        )


def text_or_refusal(message: dict) -> str:
    """The reply's text, else the refusal OpenAI's format gives in its place, else
    an empty text, so the counts that came with it are still recorded.
    """
    for key in ("content", "refusal"):
        if isinstance(message.get(key), str):
            return message[key]
    return ""


def count_or_none(value: object) -> int | None:
    """A token count as the provider gave it, or None when it is not a whole number."""
    return value if isinstance(value, int) and not isinstance(value, bool) else None

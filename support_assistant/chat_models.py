"""The model the assistant calls: the swap point, and a scripted model for tests."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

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

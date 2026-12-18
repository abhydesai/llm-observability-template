"""The trace store's swap point: what the library needs from a store."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from opentelemetry.sdk.trace.export import SpanExporter

from llm_observability.feedback import Feedback, RequestRef


class FeedbackStore(Protocol):
    """Writes one feedback record against one request. It may raise."""

    def write_feedback(self, request: RequestRef, feedback: Feedback) -> None: ...


@dataclass(frozen=True)
class Store:
    """A trace store: where spans and feedback go, and the attributes it reads."""

    span_exporter: SpanExporter
    resource_attributes: Mapping[str, str]
    # Extra attributes per kind of step, keyed by the names in span_attribute_names.
    step_attributes: Mapping[str, Mapping[str, str]]
    feedback_store: FeedbackStore

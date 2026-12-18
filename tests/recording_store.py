"""A `Store` that keeps spans in memory and feedback in a list, for the tests."""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from llm_observability.capture_content import Redactor
from llm_observability.create_observability import create_observability
from llm_observability.feedback import Feedback, RequestRef
from llm_observability.observability_settings import ObservabilitySettings
from llm_observability.observe_steps import Observability
from llm_observability.store import FeedbackStore, Store

STEP_ATTRIBUTES = {
    "request": {"made_up.kind": "REQUEST_KIND"},
    "model_call": {"made_up.kind": "MODEL_KIND"},
    "retrieval": {"made_up.kind": "RETRIEVAL_KIND"},
    "tool_call": {"made_up.kind": "TOOL_KIND"},
    "wait_on_person": {"made_up.kind": "WAIT_KIND"},
}


@dataclass
class FeedbackList:
    """Keeps each feedback record it is given."""

    written: list[tuple[RequestRef, Feedback]] = field(default_factory=list)

    def write_feedback(self, request: RequestRef, feedback: Feedback) -> None:
        self.written.append((request, feedback))


@dataclass
class Recording:
    """The object under test and what it sent."""

    observability: Observability
    exporter: InMemorySpanExporter
    feedback: FeedbackList

    def spans(self) -> list[ReadableSpan]:
        """Flushes, then returns every span exported so far, in the order they ended."""
        self.observability.flush()
        return list(self.exporter.get_finished_spans())

    def span(self, name: str) -> ReadableSpan:
        """Returns the one exported span of that name."""
        found = [span for span in self.spans() if span.name == name]
        assert len(found) == 1, f"{len(found)} spans named {name}"
        return found[0]


def parent_span_id(span: ReadableSpan) -> int | None:
    """Returns the span id of a span's parent, or None for the first span of a trace."""
    return span.parent.span_id if span.parent is not None else None


def keep_text(text: str) -> str:
    """A redaction function that changes nothing."""
    return text


def start_recording(
    settings: ObservabilitySettings | None = None,
    redact: Redactor = keep_text,
    resource_attributes: dict[str, str] | None = None,
    step_attributes: dict[str, dict[str, str]] | None = None,
    clock_unix_nano: Callable[[], int] = time.time_ns,
    feedback_store: FeedbackStore | None = None,
) -> Recording:
    """Creates an `Observability` whose spans go to memory."""
    exporter = InMemorySpanExporter()
    feedback = FeedbackList()
    store = Store(
        span_exporter=exporter,
        resource_attributes=resource_attributes or {"made_up.project": "the-project"},
        step_attributes=step_attributes or STEP_ATTRIBUTES,
        feedback_store=feedback_store or feedback,
    )
    observability = create_observability(
        settings or ObservabilitySettings(project_name="the-project"),
        redact=redact,
        store=store,
        clock_unix_nano=clock_unix_nano,
    )
    return Recording(observability, exporter, feedback)


class BrokenExporter(SpanExporter):
    """An exporter that raises on every call, as a store that is down may."""

    def __init__(self) -> None:
        self.exports_tried = 0

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        self.exports_tried += 1
        raise ConnectionError("the store is down")

    def force_flush(self, timeout_millis: int = 30_000) -> bool:
        raise ConnectionError("the store is down")

    def shutdown(self) -> None:
        raise ConnectionError("the store is down")

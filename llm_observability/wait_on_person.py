"""A wait on a person: saved when it starts, recorded as one span when the person answers.

A wait can outlast the process that started it, so no span is held open. The saved
record is plain data that the application keeps with its pending task.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from opentelemetry import trace
from opentelemetry.trace import Tracer
from opentelemetry.util.types import AttributeValue

from llm_observability import span_attribute_names as names
from llm_observability.trace_headers import current_trace_headers, read_incoming_context


@dataclass(frozen=True)
class PendingWait:
    """A wait that has started. Plain fields, so an application can store it as JSON."""

    name: str
    traceparent: str | None  # none when nothing was being recorded
    started_at_unix_nano: int


def begin_wait(name: str, clock_unix_nano: Callable[[], int]) -> PendingWait:
    """Saves the current span's header and the time, and marks the wait on that span.

    The event and the saved record carry the same time, read once from the clock.
    """
    started = clock_unix_nano()
    trace.get_current_span().add_event(
        names.WAIT_STARTED_EVENT, {names.WAIT_NAME: name}, timestamp=started
    )
    return PendingWait(
        name=name,
        traceparent=current_trace_headers().get("traceparent"),
        started_at_unix_nano=started,
    )


def finish_wait(
    pending: PendingWait,
    tracer: Tracer,
    attributes: Mapping[str, AttributeValue],
    clock_unix_nano: Callable[[], int],
) -> dict[str, str]:
    """Records the wait as a span from the saved time to now, under the span that began it.

    Returns headers that name the wait span. A wait with no header, or one that cannot be
    read, is recorded in a new trace. A clock that went backwards ends the span at its
    start. The saved time is trusted to be the integer `begin_wait` wrote; a record
    changed by hand is not meant to be covered.
    """
    header = {"traceparent": pending.traceparent} if pending.traceparent else None
    started = pending.started_at_unix_nano
    span = tracer.start_span(
        pending.name,
        context=read_incoming_context(header),
        attributes=attributes,
        start_time=started,
        record_exception=False,
        set_status_on_exception=False,
    )
    span.end(end_time=max(clock_unix_nano(), started))
    return current_trace_headers(trace.set_span_in_context(span))

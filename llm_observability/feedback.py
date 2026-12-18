"""What a person said about one answer, and the reference to the request it is about."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RequestRef:
    """Names one request. Plain fields, so an application can store it as JSON."""

    trace_id: str  # 32 hex characters
    span_id: str  # the request's own span, 16 hex characters


@dataclass(frozen=True)
class Feedback:
    """A rating, a correction or a note; at least one is set."""

    rating: str | None = None  # a label the application chooses, such as "good"
    correction: str | None = None
    note: str | None = None

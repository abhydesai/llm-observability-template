"""What a person said about one answer, the reference to its request, and recording it."""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass

from llm_observability.capture_content import Redactor, redact_or_none

logger = logging.getLogger("llm_observability")

TRACE_ID = re.compile(r"[0-9a-f]{32}")
SPAN_ID = re.compile(r"[0-9a-f]{16}")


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


def record_feedback(
    request: RequestRef | None,
    feedback: Feedback,
    *,
    write: Callable[[RequestRef, Feedback], None],
    redact: Redactor,
) -> bool:
    """Redacts the correction and the note, then writes the feedback; true if the store
    took it.

    A missing reference, a malformed id, nothing left after redaction, or any
    `Exception` from `write` gives false and raises nothing. An id is checked as
    lowercase hex of the right length, not zero, as `RequestHandle` writes it; other
    forms are refused rather than read.
    """
    if request is None or not is_well_formed(request):
        logger.warning("Feedback was not recorded: no request, or a malformed one")
        return False
    redacted = Feedback(
        rating=feedback.rating,
        correction=redacted_text(redact, feedback.correction, "feedback correction"),
        note=redacted_text(redact, feedback.note, "feedback note"),
    )
    if redacted == Feedback():
        return False
    try:
        write(request, redacted)
    except Exception as error:  # noqa: BLE001  # recording never changes the answer
        logger.warning(
            "Feedback was not recorded: the store raised %s", type(error).__name__
        )
        return False
    return True


def is_well_formed(request: RequestRef) -> bool:
    """Whether both ids are lowercase hex of the right length and not all zeros."""
    return all(
        isinstance(value, str) and pattern.fullmatch(value) and value.strip("0")
        for value, pattern in ((request.trace_id, TRACE_ID), (request.span_id, SPAN_ID))
    )


def redacted_text(redact: Redactor, text: str | None, kind: str) -> str | None:
    """A text through `redact`, or None when there is none or `redact` fails on it."""
    return None if text is None else redact_or_none(redact, text, kind)

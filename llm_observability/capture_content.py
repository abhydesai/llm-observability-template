"""The only place text reaches a span: the capture setting, then redaction."""

import logging
from collections.abc import Callable, Sequence

from opentelemetry.trace import Span

from llm_observability import span_attribute_names as names

Redactor = Callable[[str], str]

logger = logging.getLogger("llm_observability")


def redact_or_none(redact: Redactor, text: str, kind: str) -> str | None:
    """Returns `redact`'s output, or None when it raises or returns a non-string.

    A failure is logged with `kind` and the exception's class only, since the message
    may repeat the text. Any `Exception` from `redact` counts; nothing else is covered.
    """
    # Logging the exception with its traceback would write the message.
    try:
        result = redact(text)
    except Exception as error:  # noqa: BLE001
        log_not_recorded(kind, f"redaction raised {type(error).__name__}")
        return None
    if not isinstance(result, str):
        log_not_recorded(kind, f"redaction returned {type(result).__name__}")
        return None
    return result


def log_not_recorded(kind: str, what_happened: str) -> None:
    """Logs that a text was left out, without the text."""
    warn("The %s was not recorded: %s", kind, what_happened)


def warn(message: str, *args: object) -> None:
    """Logs a warning, best-effort: an `Exception` from a log handler is swallowed.

    The library's warnings sit on paths that must leave the caller's result or
    exception unchanged. Anything other than an `Exception` is not covered.
    """
    try:
        logger.warning(message, *args)
    except Exception:  # noqa: BLE001, S110  # a log write never changes the answer
        pass


class ContentCapture:
    """Decides what of a text is recorded: nothing with capture off, else `redact`'s output."""

    def __init__(self, capture_content: bool, redact: Redactor) -> None:
        self._capture_content = capture_content
        self._redact = redact

    def redacted(self, span: Span, texts: Sequence[str], kind: str) -> list[str] | None:
        """Returns the texts as `redact` gives them, or None when none is to be recorded.

        A redaction that fails on one of `texts` drops all of them and marks the span.
        """
        if not self.records_text(span):
            return None
        results: list[str] = []
        for text in texts:
            result = redact_or_none(self._redact, text, kind)
            if result is None:
                span.set_attribute(names.CONTENT_DROPPED, True)
                return None
            results.append(result)
        return results

    def records_text(self, span: Span) -> bool:
        """Whether text given for this span would be recorded at all."""
        return self._capture_content and span.is_recording()

    def drop(self, span: Span, kind: str, what_happened: str) -> None:
        """Marks the span as missing a text, and logs what happened without the text."""
        span.set_attribute(names.CONTENT_DROPPED, True)
        log_not_recorded(kind, what_happened)

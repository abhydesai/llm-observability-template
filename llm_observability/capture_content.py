"""The only place text reaches a span: the capture setting, then redaction."""

import logging
from collections.abc import Callable, Sequence

from opentelemetry.trace import Span

from llm_observability import span_attribute_names as names

Redactor = Callable[[str], str]

logger = logging.getLogger("llm_observability")


class ContentCapture:
    """Decides what of a text is recorded: nothing with capture off, else `redact`'s output."""

    def __init__(self, capture_content: bool, redact: Redactor) -> None:
        self._capture_content = capture_content
        self._redact = redact

    def redacted(self, span: Span, texts: Sequence[str], kind: str) -> list[str] | None:
        """Returns the texts as `redact` gives them, or None when none is to be recorded.

        A redaction that raises or returns a non-string drops all of `texts`, marks the
        span, and logs `kind` and the exception's class only, since the message may
        repeat the text. Any `Exception` from `redact` counts; nothing else is covered.
        """
        if not self._capture_content or not span.is_recording():
            return None
        results: list[str] = []
        for text in texts:
            # Any failure of the team's function drops the text. Logging it with its
            # traceback would write the message, so only the class is kept.
            try:
                result = self._redact(text)
            except Exception as error:  # noqa: BLE001
                self._drop(span, kind, f"raised {type(error).__name__}")
                return None
            if not isinstance(result, str):
                self._drop(span, kind, f"returned {type(result).__name__}")
                return None
            results.append(result)
        return results

    def _drop(self, span: Span, kind: str, what_happened: str) -> None:
        span.set_attribute(names.CONTENT_DROPPED, True)
        logger.warning("The %s was not recorded: redaction %s", kind, what_happened)

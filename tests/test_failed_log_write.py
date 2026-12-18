"""Rules 8 and 17 when a log handler raises: the library's warnings never reach the caller."""

import logging
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from llm_observability.feedback import Feedback, RequestRef, record_feedback
from llm_observability.observability_settings import ObservabilitySettings
from tests.recording_store import Recording, start_recording


class OrderNotFound(LookupError):
    pass


def raise_on_redact(text: str) -> str:
    raise ValueError("redaction broke")


class MessageThatRaises(LookupError):
    def __str__(self) -> str:
        raise RuntimeError("no message")


def store_that_raises(request: RequestRef, feedback: Feedback) -> None:
    raise ConnectionError("store down")


@pytest.fixture
def broken_log_handler(tmp_path: Path) -> Iterator[None]:
    """A file handler whose folder is gone, so each warning it takes raises."""
    log_folder = tmp_path / "logs"
    log_folder.mkdir()
    handler = logging.FileHandler(log_folder / "app.log", delay=True)
    handler.setLevel(logging.WARNING)
    logger = logging.getLogger("llm_observability")
    logger.addHandler(handler)
    shutil.rmtree(log_folder)
    try:
        yield
    finally:
        logger.removeHandler(handler)
        handler.close()


def caught_from_a_tool_call(recording: Recording, raised: Exception) -> BaseException:
    """Raises `raised` inside a tool call and returns what reached the caller."""
    try:
        with (
            pytest.raises(BaseException) as caught,
            recording.observability.tool_call("lookup"),
        ):
            raise raised
    finally:
        recording.observability.shutdown()
    return caught.value


@pytest.mark.usefixtures("broken_log_handler")
def test_a_failing_log_handler_does_not_replace_the_callers_exception() -> None:
    settings = ObservabilitySettings(project_name="the-project", capture_content=True)
    recording = start_recording(settings=settings, redact=raise_on_redact)
    raised = OrderNotFound("no order A-9999 for jane@example.com")
    assert caught_from_a_tool_call(recording, raised) is raised


@pytest.mark.usefixtures("broken_log_handler")
def test_a_failing_log_handler_does_not_make_feedback_raise(recording: Recording) -> None:
    assert recording.observability.record_feedback(None, Feedback("poor")) is False
    malformed = RequestRef(trace_id="not-hex", span_id="b" * 16)
    assert recording.observability.record_feedback(malformed, Feedback("poor")) is False
    assert (
        record_feedback(
            RequestRef(trace_id="a" * 32, span_id="b" * 16),
            Feedback("poor"),
            write=store_that_raises,
            redact=str,
        )
        is False
    )


@pytest.mark.usefixtures("broken_log_handler")
def test_a_failing_log_handler_on_a_dropped_message_keeps_the_exception() -> None:
    settings = ObservabilitySettings(project_name="the-project", capture_content=True)
    recording = start_recording(settings=settings)
    raised = MessageThatRaises()
    assert caught_from_a_tool_call(recording, raised) is raised

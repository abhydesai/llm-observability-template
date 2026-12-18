"""Rules 8 and 20 when a log handler raises: the library's warnings never reach the caller."""

import logging
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from llm_observability.feedback import Feedback, RequestRef
from llm_observability.observability_settings import ObservabilitySettings
from tests.recording_store import start_recording


class OrderNotFound(LookupError):
    pass


def raise_on_redact(text: str) -> str:
    raise ValueError("redaction broke")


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


@pytest.mark.usefixtures("broken_log_handler")
def test_a_failing_log_handler_does_not_replace_the_callers_exception() -> None:
    settings = ObservabilitySettings(project_name="the-project", capture_content=True)
    recording = start_recording(settings=settings, redact=raise_on_redact)
    raised = OrderNotFound("no order A-9999 for jane@example.com")
    with (
        pytest.raises(BaseException) as caught,
        recording.observability.tool_call("lookup"),
    ):
        raise raised
    assert caught.value is raised


@pytest.mark.usefixtures("broken_log_handler")
def test_a_failing_log_handler_does_not_make_feedback_raise() -> None:
    recording = start_recording()
    assert recording.observability.record_feedback(None, Feedback("poor")) is False
    malformed = RequestRef(trace_id="not-hex", span_id="b" * 16)
    assert recording.observability.record_feedback(malformed, Feedback("poor")) is False

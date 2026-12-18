"""Rule 26: the demo completes on the scripted model with a store that is down."""

from pathlib import Path

import pytest

from llm_observability.create_observability import create_observability
from llm_observability.observability_settings import ObservabilitySettings
from llm_observability.store import Store
from support_assistant import run_demo
from support_assistant.chat_models import HttpChatModel, ScriptedChatModel
from tests.recording_store import (
    STEP_ATTRIBUTES,
    BrokenExporter,
    FeedbackList,
    Recording,
)


def no_sleep(seconds: float) -> None:
    """The order system's delay, skipped."""


def test_the_demo_completes_and_returns_four_trace_ids_with_an_exporter_that_raises(
    capsys: pytest.CaptureFixture[str],
) -> None:
    store = Store(BrokenExporter(), {}, STEP_ATTRIBUTES, FeedbackList())
    observability = create_observability(
        ObservabilitySettings(project_name="shop", capture_content=True),
        redact=run_demo.mask_email_addresses,
        store=store,
    )
    trace_ids = run_demo.run_demo_requests(observability, ScriptedChatModel(), no_sleep)
    observability.shutdown()
    assert len(trace_ids) == 4
    assert all(trace_id and len(trace_id) == 32 for trace_id in trace_ids)
    assert len(set(trace_ids)) == 4
    assert capsys.readouterr().out.count(ScriptedChatModel.text) == 5


def test_the_demo_records_the_four_traces_and_the_poor_rating(
    recording: Recording, capsys: pytest.CaptureFixture[str]
) -> None:
    run_demo.run_demo_requests(recording.observability, ScriptedChatModel(), no_sleep)
    traces = {span.context.trace_id for span in recording.spans()}
    assert len(traces) == 4
    ((_, feedback),) = recording.feedback.written
    assert feedback.rating == "poor"


def test_email_addresses_are_masked() -> None:
    masked = run_demo.mask_email_addresses("Mail jane.doe+shop@example.co.uk today")
    assert masked == "Mail [email] today"


def test_the_env_file_is_read_and_the_process_variables_win(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# a comment\n\nLLM_OBS_PROJECT = from-file\nSUPPORT_MODEL_NAME=small\n"
        'LLM_OBS_CAPTURE_CONTENT=\nno equals sign\nSUPPORT_MODEL_API_KEY="k-1"\n',
        encoding="utf-8",
    )
    file_values = run_demo.read_env_file(env_file)
    environ = run_demo.demo_environment(file_values, {"SUPPORT_MODEL_NAME": "other"})
    assert environ["LLM_OBS_PROJECT"] == "from-file"
    assert environ["SUPPORT_MODEL_NAME"] == "other"
    assert environ["LLM_OBS_CAPTURE_CONTENT"] == "true"
    assert environ["SUPPORT_MODEL_API_KEY"] == "k-1"
    assert run_demo.read_env_file(tmp_path / "missing.env") == {}


def test_with_no_settings_the_demo_names_its_project_and_captures_text() -> None:
    environ = run_demo.demo_environment({}, {"LLM_OBS_CAPTURE_CONTENT": "false"})
    assert environ["LLM_OBS_PROJECT"] == "support-assistant"
    assert environ["LLM_OBS_CAPTURE_CONTENT"] == "false"


def test_the_http_model_is_used_only_with_its_address_and_name() -> None:
    both = {"SUPPORT_MODEL_BASE_URL": "http://models.test", "SUPPORT_MODEL_NAME": "m"}
    assert isinstance(run_demo.chat_model_from_environment(both), HttpChatModel)
    only_url = {"SUPPORT_MODEL_BASE_URL": "http://models.test"}
    assert isinstance(run_demo.chat_model_from_environment(only_url), ScriptedChatModel)


def test_run_demo_reads_the_env_file_in_the_current_folder(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    recording: Recording,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / ".env").write_text("LLM_OBS_PROJECT=from-file\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    settings_seen: list[ObservabilitySettings] = []

    def to_memory(settings: ObservabilitySettings, **_: object) -> object:
        settings_seen.append(settings)
        return recording.observability

    monkeypatch.setattr(run_demo, "create_observability", to_memory)
    monkeypatch.setattr(run_demo.time, "sleep", no_sleep)
    run_demo.run_demo()
    assert settings_seen[0].project_name == "from-file"
    assert settings_seen[0].capture_content is True

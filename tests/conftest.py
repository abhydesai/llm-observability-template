"""Settings shared by every test: no key and no store address from the machine."""

import os
from collections.abc import Iterator

import pytest

from tests.recording_store import Recording, start_recording

# The variables the library and the demo read. A test sets the ones it needs.
READ_FROM_THE_ENVIRONMENT = (
    "LLM_OBS_PROJECT",
    "LLM_OBS_STORE_URL",
    "LLM_OBS_STORE_API_KEY",
    "LLM_OBS_CAPTURE_CONTENT",
    "SUPPORT_MODEL_BASE_URL",
    "SUPPORT_MODEL_NAME",
    "SUPPORT_MODEL_API_KEY",
)

# OpenTelemetry's own variable that turns recording off; a test sets it when it needs.
OPENTELEMETRY_SWITCH = "OTEL_SDK_DISABLED"

# OpenTelemetry's variables for the exporter and the batch processor, which would change
# the headers, the body or the timing the tests check.
OPENTELEMETRY_PREFIXES = ("OTEL_EXPORTER_OTLP_", "OTEL_BSP_")


@pytest.fixture(autouse=True)
def no_settings_from_the_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    """Removes the variables above, so a key on the developer's machine is not read."""
    for name in (*READ_FROM_THE_ENVIRONMENT, OPENTELEMETRY_SWITCH):
        monkeypatch.delenv(name, raising=False)
    for name in list(os.environ):
        if name.startswith(OPENTELEMETRY_PREFIXES):
            monkeypatch.delenv(name)


@pytest.fixture
def recording() -> Iterator[Recording]:
    """An `Observability` whose spans go to memory, shut down after the test."""
    started = start_recording()
    yield started
    started.observability.shutdown()

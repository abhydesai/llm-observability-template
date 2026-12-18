"""Settings shared by every test: no key and no store address from the machine."""

import pytest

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


@pytest.fixture(autouse=True)
def no_settings_from_the_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    """Removes the variables above, so a key on the developer's machine is not read."""
    for name in READ_FROM_THE_ENVIRONMENT:
        monkeypatch.delenv(name, raising=False)

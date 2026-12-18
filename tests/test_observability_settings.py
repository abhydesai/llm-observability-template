"""Rule 13 and the reading of the settings from the environment."""

import pytest

from llm_observability.observability_settings import (
    DEFAULT_STORE_URL,
    load_settings_from_environment,
)


@pytest.mark.parametrize("value", ["true", "True", "TRUE", "1", "yes", " true", ""])
def test_only_the_exact_value_true_turns_capture_on(value: str) -> None:
    environ = {"LLM_OBS_PROJECT": "p", "LLM_OBS_CAPTURE_CONTENT": value}
    assert load_settings_from_environment(environ).capture_content is (value == "true")


def test_capture_is_off_when_the_variable_is_unset() -> None:
    assert (
        load_settings_from_environment({"LLM_OBS_PROJECT": "p"}).capture_content is False
    )


def test_empty_variables_give_the_defaults() -> None:
    environ = {
        "LLM_OBS_PROJECT": "p",
        "LLM_OBS_STORE_URL": "",
        "LLM_OBS_STORE_API_KEY": "",
    }
    settings = load_settings_from_environment(environ)
    assert settings.store_url == DEFAULT_STORE_URL
    assert settings.store_api_key is None


def test_the_variables_set_the_project_the_address_and_the_key() -> None:
    environ = {
        "LLM_OBS_PROJECT": "support",
        "LLM_OBS_STORE_URL": "http://phoenix.internal:6006",
        "LLM_OBS_STORE_API_KEY": "made-up-key",
    }
    settings = load_settings_from_environment(environ)
    assert settings.project_name == "support"
    assert settings.store_url == "http://phoenix.internal:6006"
    assert settings.store_api_key == "made-up-key"


@pytest.mark.parametrize("environ", [{}, {"LLM_OBS_PROJECT": "  "}])
def test_a_missing_project_is_refused(environ: dict[str, str]) -> None:
    with pytest.raises(ValueError, match="LLM_OBS_PROJECT"):
        load_settings_from_environment(environ)

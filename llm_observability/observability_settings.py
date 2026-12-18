"""The library's settings and the environment variables they are read from."""

from collections.abc import Mapping
from dataclasses import dataclass

DEFAULT_STORE_URL = "http://localhost:6006"


@dataclass(frozen=True)
class ObservabilitySettings:
    """Where traces go and whether text is recorded."""

    project_name: str
    store_url: str = DEFAULT_STORE_URL
    store_api_key: str | None = None
    capture_content: bool = False


def load_settings_from_environment(environ: Mapping[str, str]) -> ObservabilitySettings:
    """Reads the settings; an empty variable counts as unset.

    Raises ValueError when `LLM_OBS_PROJECT` is unset, since every trace needs a project.
    """
    project_name = environ.get("LLM_OBS_PROJECT", "").strip()
    if not project_name:
        raise ValueError("LLM_OBS_PROJECT is not set; it names the project of the traces")
    return ObservabilitySettings(
        project_name=project_name,
        store_url=environ.get("LLM_OBS_STORE_URL", "").strip() or DEFAULT_STORE_URL,
        store_api_key=environ.get("LLM_OBS_STORE_API_KEY", "").strip() or None,
        capture_content=environ.get("LLM_OBS_CAPTURE_CONTENT") == "true",
    )

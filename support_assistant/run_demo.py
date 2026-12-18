"""The demo: four requests whose traces show each kind of step. Run it with
`uv run python -m support_assistant.run_demo`.
"""

import os
import re
import time
from collections.abc import Callable, Mapping
from pathlib import Path

from llm_observability.create_observability import create_observability
from llm_observability.feedback import Feedback
from llm_observability.observability_settings import load_settings_from_environment
from llm_observability.observe_steps import Observability
from support_assistant.answer_support_question import (
    answer_support_question,
    resume_after_approval,
)
from support_assistant.chat_models import ChatModel, HttpChatModel, ScriptedChatModel

EMAIL_ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")

# The demo's own defaults, used when the variable is unset or empty. Capture is on
# because every text in the demo is made up; `false` turns it off.
DEMO_DEFAULTS = {
    "LLM_OBS_PROJECT": "support-assistant",
    "LLM_OBS_CAPTURE_CONTENT": "true",
}


def mask_email_addresses(text: str) -> str:
    """The demo's redaction function. It shows where redaction goes; it does not
    detect personal data.
    """
    return EMAIL_ADDRESS.sub("[email]", text)


def read_env_file(path: Path) -> dict[str, str]:
    """The `NAME=value` lines of a `.env` file, or nothing when there is none.

    Blank lines and lines starting with `#` are skipped, spaces around the name and the
    value are removed, and so is one pair of quotes around the value. A `#` after a
    value, `export` and line continuations are not read.
    """
    if not path.is_file():
        return {}
    pairs = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        name, equals, value = line.partition("=")
        if equals and not name.strip().startswith("#"):
            pairs[name.strip()] = unquoted(value.strip())
    return pairs


def unquoted(value: str) -> str:
    """The value without one pair of matching quotes around it."""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def demo_environment(file_values: Mapping[str, str], process: Mapping[str, str]) -> dict:
    """The process's variables over the file's, then the demo's defaults where empty."""
    environ = {**file_values, **process}
    for name, default in DEMO_DEFAULTS.items():
        if not environ.get(name, "").strip():
            environ[name] = default
    return environ


def chat_model_from_environment(environ: Mapping[str, str]) -> ChatModel:
    """The HTTP model when its address and model name are set, else the scripted one."""
    base_url = environ.get("SUPPORT_MODEL_BASE_URL", "").strip()
    name = environ.get("SUPPORT_MODEL_NAME", "").strip()
    if not (base_url and name):
        return ScriptedChatModel()
    api_key = environ.get("SUPPORT_MODEL_API_KEY", "").strip() or None
    return HttpChatModel(base_url, name, api_key)


def run_demo_requests(
    observability: Observability,
    model: ChatModel,
    sleep: Callable[[float], None] = time.sleep,
) -> list[str | None]:
    """Runs the four requests, prints each answer, and returns their trace ids."""
    answers = [
        answer_support_question(
            "Where is my order?",
            order_id,
            observability=observability,
            model=model,
            sleep=sleep,
        )
        for order_id in ("A-1001", "A-1002", "A-9999")
    ]
    pending = answer_support_question(
        "Can I get a refund for my order?",
        "A-1003",
        observability=observability,
        model=model,
        sleep=sleep,
    )
    print(f"Pending: {pending.text}")
    if pending.pending_refund is not None:  # a staff member approves it
        pending = resume_after_approval(
            pending.pending_refund, True, observability=observability, model=model
        )
    answers.append(pending)
    feedback = Feedback(rating="poor", note="Took too long. Reply to jane@example.com")
    observability.record_feedback(pending.request, feedback)
    trace_ids = [
        answer.request.trace_id if answer.request else None for answer in answers
    ]
    for answer, trace_id in zip(answers, trace_ids, strict=True):
        print(f"{trace_id}: {answer.text}")
    return trace_ids


def run_demo() -> None:
    """Reads the settings, runs the four requests and sends their spans."""
    environ = demo_environment(read_env_file(Path(".env")), os.environ)
    observability = create_observability(
        load_settings_from_environment(environ), redact=mask_email_addresses
    )
    try:
        model = chat_model_from_environment(environ)
        run_demo_requests(observability, model, time.sleep)
    finally:
        observability.shutdown()


if __name__ == "__main__":
    run_demo()

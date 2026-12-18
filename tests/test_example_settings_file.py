"""Rule 25: every variable `.env.example` names is removed from the tests' environment."""

from pathlib import Path

from tests.conftest import READ_FROM_THE_ENVIRONMENT

EXAMPLE_FILE = Path(__file__).parent.parent / ".env.example"


def test_the_tests_remove_every_variable_the_example_file_names() -> None:
    lines = EXAMPLE_FILE.read_text(encoding="utf-8").splitlines()
    named = {line.split("=")[0] for line in lines if line and not line.startswith("#")}
    assert named == set(READ_FROM_THE_ENVIRONMENT)

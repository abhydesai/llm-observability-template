"""Rules 24 and 25: the library stands alone, and the tests reach no network."""

import ast
import socket
from pathlib import Path

import pytest
from pytest_socket import SocketBlockedError

import llm_observability

LIBRARY_FOLDER = Path(llm_observability.__file__).parent


def imported_module_names(source: str) -> set[str]:
    """Returns the absolute module names of a file's import statements.

    Relative imports cannot leave the package, so they are skipped. An import made at
    run time, through `importlib`, is not seen; the library has no reason to make one.
    """
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module)
    return names


def test_no_library_module_imports_the_example() -> None:
    files = sorted(LIBRARY_FOLDER.rglob("*.py"))
    assert files
    for path in files:
        for name in imported_module_names(path.read_text(encoding="utf-8")):
            top = name.split(".")[0]
            assert top != "support_assistant", f"{path.name} imports {name}"


def test_the_import_check_sees_both_forms_of_import() -> None:
    source = (
        "import support_assistant.run_demo\nfrom support_assistant import shop_data\n"
    )
    assert imported_module_names(source) == {
        "support_assistant.run_demo",
        "support_assistant",
    }


# pytest-socket warns as it refuses, and here the refusal is what the test expects.
@pytest.mark.filterwarnings("ignore:A test tried to use socket")
def test_a_test_cannot_open_a_network_connection() -> None:
    with pytest.raises(SocketBlockedError):
        socket.socket(socket.AF_INET, socket.SOCK_STREAM)

"""``.env.example`` names every variable the server reads, and nothing it does not.

An installer has no other list. The names are read in the code itself: the argument of
``os.getenv`` and its like, a constant followed to its value.
"""
import ast
import re
import subprocess
import sys
from pathlib import Path

import pytest

from services.media_manager.categories import _DEFAULT_CATEGORY_SPECS

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
NOT_THE_SERVER = {"tests", "scripts", "alembic", "__pycache__"}
READERS = ("getenv", "environ.get", "env_truthy", "env_int")
# Read from a table, by a variable this test cannot follow.
MEDIA_FOLDERS = {variable for _, _, variable in _DEFAULT_CATEGORY_SPECS}


def _trees() -> list[ast.Module]:
    return [
        ast.parse(path.read_text(encoding="utf-8")) for path in BACKEND.rglob("*.py")
        if not NOT_THE_SERVER & set(path.relative_to(BACKEND).parts)
    ]


def _text_constants(trees: list[ast.Module]) -> dict[str, set[str]]:
    values: dict[str, set[str]] = {}
    for node in (node for tree in trees for node in tree.body):
        target = node.targets[0] if isinstance(node, ast.Assign) else getattr(node, "target", None)
        value = getattr(node, "value", None)
        if isinstance(target, ast.Name) and isinstance(value, ast.Constant) and isinstance(value.value, str):
            values.setdefault(target.id, set()).add(value.value)
    return values


def _names_read(trees: list[ast.Module]) -> set[str]:
    constants = _text_constants(trees)
    names: set[str] = set()
    for node in (node for tree in trees for node in ast.walk(tree)):
        if isinstance(node, ast.Call) and node.args and ast.unparse(node.func).endswith(READERS):
            name = node.args[0]
        elif isinstance(node, ast.Subscript) and ast.unparse(node.value).endswith("environ"):
            name = node.slice
        else:
            continue
        if isinstance(name, ast.Constant):
            names.add(name.value)
        else:
            names |= constants.get(ast.unparse(name).split(".")[-1], set())
    return names


def _names_in_the_example() -> set[str]:
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    return set(re.findall(r"^#? ?([A-Z][A-Z0-9_]+)=", text, re.MULTILINE))


def test_the_example_and_the_server_name_the_same_variables():
    read = _names_read(_trees()) | MEDIA_FOLDERS
    # It sees a plain name, one behind a constant, and one behind a helper.
    assert {"ENV", "TRUSTED_PROXIES", "MK_DNS_CACHE_TTL_SECONDS"} <= read
    example = _names_in_the_example()
    entrypoint = (ROOT / "entrypoint.sh").read_text(encoding="utf-8")
    read |= set(re.findall(r"\$\{([A-Z_]+):-", entrypoint))

    assert read - example == set(), "read by the server, missing from .env.example"
    assert example - read == set(), "in .env.example, read nowhere"


@pytest.mark.parametrize(("given", "language"), [
    ("en", "en"), ("EN", "en"), (" en-US ", "en"), ('"en"', "en"), ("", "fr"), ("english", "fr"), (None, "fr"),
])
def test_the_default_language_is_understood_however_it_is_written(monkeypatch, given, language):
    if given is None:
        monkeypatch.delenv("MK_DEFAULT_LOCALE", raising=False)
    else:
        monkeypatch.setenv("MK_DEFAULT_LOCALE", given)
    code = "from core.i18n import resolve_locale; print(resolve_locale(None, None))"
    done = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True, check=True)
    assert done.stdout.strip() == language

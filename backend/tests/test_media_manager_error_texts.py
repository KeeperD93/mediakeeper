"""Every error code the media manager can answer with has a text in each language."""
from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_SERVICES = _ROOT / "backend" / "services"
_SOURCES = [
    *(_SERVICES / "media_manager").glob("*.py"),
    *(_ROOT / "backend" / "api" / "media").glob("*.py"),
    _SERVICES / "path_config.py",
]
_LOCALES = _ROOT / "frontend" / "src" / "locales"

# Codes left without a text, and why.
_WITHOUT_TEXT = {
    # Reason of a failed merge, sent beside destination_exists_merge_failed.
    "merge_failed",
    "partial_merge_failed",
    "source_not_a_directory",
    # Path checks the media manager never asks for.
    "file_type_not_allowed",
    "must_be_file",
    # Sent as directory_not_found.
    "path_not_found",
    # A batch of one rename always has a result.
    "no_result",
    # A sentence, not a code: the screens show their own message instead.
    "Unknown category",
}


def _strings(node: ast.AST) -> set[str]:
    """The strings under a node, without the detail a code may carry ("code: detail")."""
    return {
        child.value.partition(":")[0]
        for child in ast.walk(node)
        if isinstance(child, ast.Constant) and isinstance(child.value, str)
    }


def _codes(source: Path) -> set[str]:
    codes: set[str] = set()
    for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
        match node:
            case ast.Dict(keys=keys, values=values):
                for key, value in zip(keys, values, strict=True):
                    if isinstance(key, ast.Constant) and key.value == "error":
                        codes |= _strings(value)
            case ast.Assign(targets=[ast.Name(id="error")], value=value):
                codes |= _strings(value)
            case ast.Call(func=ast.Name(id="HTTPException")):
                codes |= _strings(node)
            # A helper hands its code back as ``str | None``, alone or in a tuple.
            case ast.FunctionDef(returns=ast.AST()) | ast.AsyncFunctionDef(returns=ast.AST()):
                if "str | None" in ast.unparse(node.returns):
                    for child in ast.walk(node):
                        if isinstance(child, ast.Return) and child.value:
                            codes |= _strings(child.value)
    return codes


_CODES = set().union(*map(_codes, _SOURCES))


def test_the_codes_left_out_still_exist():
    assert _WITHOUT_TEXT - _CODES == set()


@pytest.mark.parametrize("locale", ["fr", "en"])
def test_every_code_has_a_text(locale):
    messages = json.loads((_LOCALES / f"{locale}.json").read_text(encoding="utf-8"))
    texts = messages["common"]["apiError"] | messages["mediaManager"].get("errors", {})
    assert sorted(_CODES - _WITHOUT_TEXT - texts.keys()) == []

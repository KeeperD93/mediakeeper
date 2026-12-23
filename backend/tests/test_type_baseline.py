"""The type baseline tolerates old errors, stops new ones and leaves out known false alarms."""
import json
import subprocess

import pytest

from scripts import type_baseline

EXAMPLE = "backend/services/example.py"


def _error(message: str, rule: str | None = "reportAttributeAccessIssue") -> dict:
    error = {
        "file": str(type_baseline.REPO_ROOT / EXAMPLE),
        "severity": "error",
        "message": message,
        "range": {"start": {"line": 8, "character": 4}, "end": {"line": 8, "character": 9}},
    }
    return error | ({"rule": rule} if rule else {})


@pytest.fixture
def report(tmp_path, monkeypatch):
    """Replace the checker process by a report holding the given errors, and empty the baseline."""
    baseline = tmp_path / "type-baseline.json"
    baseline.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(type_baseline, "BASELINE_PATH", baseline)

    def install(*errors: dict, files: int = 1, returncode: int | None = None, stderr: str = "") -> None:
        output = json.dumps({"generalDiagnostics": errors, "summary": {"filesAnalyzed": files}})
        code = returncode if returncode is not None else int(bool(errors))
        result = subprocess.CompletedProcess([], code, stdout="" if stderr else output, stderr=stderr)
        monkeypatch.setattr(type_baseline.subprocess, "run", lambda *_args, **_kwargs: result)

    return install


def test_a_new_error_fails_and_names_its_place(report, capsys):
    report(_error('"mute" is not a known attribute of module "example"'))
    assert type_baseline.main([]) == 1
    assert f"{EXAMPLE}:9:5: reportAttributeAccessIssue" in capsys.readouterr().out


def test_an_old_error_passes_until_there_is_one_more(report):
    old = _error("Test message")
    report(old)
    assert type_baseline.main(["--update"]) == 0
    assert type_baseline.main([]) == 0
    report(old, old)
    assert type_baseline.main([]) == 1


@pytest.mark.parametrize("message", [
    'Type "Column[int]" is not assignable to type "int"',
    'Invalid conditional operand of type "ColumnElement[bool]"',
    'Cannot access attribute "rowcount" for class "Result[Any]"',
])
def test_the_limits_of_the_sqlalchemy_types_are_left_out(report, message):
    report(_error(message))
    assert type_baseline.main([]) == 0


def test_a_syntax_error_has_no_rule_and_still_fails(report):
    report(_error("Expected expression", rule=None))
    assert type_baseline.main([]) == 1


def test_a_warning_is_not_an_error(report):
    report(_error("Stub file found, but the source is missing") | {"severity": "warning"}, returncode=0)
    assert type_baseline.main([]) == 0


def test_a_run_that_read_nothing_is_not_a_clean_run(report):
    report(files=0)
    with pytest.raises(SystemExit, match="no file was read"):
        type_baseline.main([])


@pytest.mark.parametrize("returncode", [1, 3])
def test_a_checker_that_could_not_run_is_not_a_clean_run(report, returncode):
    report(returncode=returncode, stderr="No module named basedpyright")
    with pytest.raises(SystemExit, match="No module named basedpyright"):
        type_baseline.main([])

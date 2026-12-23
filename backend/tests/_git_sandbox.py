"""Git on throwaway repositories, for the tests of the scripts the workflows run."""
import os
import subprocess
from pathlib import Path


def clean_env(**env: str) -> dict[str, str]:
    # Run from a git hook, the tests would inherit the repository it works on, and write there.
    clean = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    clean |= {f"GIT_{who}_{what}": "alice@example.com" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")}
    # The settings of the machine could sign the commits or change the line endings.
    return clean | {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", **env}


def git(folder: Path, *args: str, **env: str) -> None:
    subprocess.run(["git", *args], cwd=folder, env=clean_env(**env), check=True, capture_output=True, text=True, timeout=60)


def run_script(folder: Path, script: Path, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
    """Run a shell script in ``folder``: through an alias, git uses its own shell, Windows having no other."""
    command = ["git", "-c", f"alias.script=!sh '{script.as_posix()}'", "script", *args]
    return subprocess.run(
        command, cwd=folder, env=clean_env(**env), check=False, capture_output=True, encoding="utf-8", timeout=60,
    )

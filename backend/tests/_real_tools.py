"""Tests that run a real program of the system instead of a fake."""
import os
import shutil

import pytest


def needs_tools(*names: str) -> pytest.MarkDecorator:
    """Skip where a tool is missing, except on GitHub: a workflow that stops installing it must fail."""
    missing = [name for name in names if not shutil.which(name)]
    return pytest.mark.skipif(
        bool(missing) and not os.getenv("GITHUB_ACTIONS"), reason=f"not installed: {', '.join(missing)}",
    )

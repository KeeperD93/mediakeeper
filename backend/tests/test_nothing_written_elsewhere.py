"""What the tests write stays in the folder of the project, on a machine with a ``/data`` folder too."""
from pathlib import Path

import pytest

from services.logs import LOG_DIR
from services.portal.image_cache import CACHE_DIR

BACKEND = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("folder", [LOG_DIR, CACHE_DIR], ids=["logs", "images"])
def test_a_folder_the_tests_write_to_is_in_the_project(folder):
    assert folder.is_relative_to(BACKEND)

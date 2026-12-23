"""The image is built from fixed parts: a rebuild of the same commit gives the same application."""
import re
from pathlib import Path

DOCKERFILE = (Path(__file__).resolve().parents[2] / "Dockerfile").read_text(encoding="utf-8")


def test_every_base_image_is_pinned_by_digest():
    images = re.findall(r"^FROM (\S+)", DOCKERFILE, re.MULTILINE)
    assert images
    assert [image for image in images if not re.search(r":\S+@sha256:[0-9a-f]{64}$", image)] == []


def test_a_lock_file_that_does_not_match_stops_the_build():
    # Any fallback after "npm ci" would install other versions without a word.
    assert re.findall(r"^RUN (npm (?:ci|i|install)\b.*)$", DOCKERFILE, re.MULTILINE) == ["npm ci --no-audit --no-fund"]

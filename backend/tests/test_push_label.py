"""The device name read from what a browser announces about itself."""
import pytest

from services.portal.push._label import device_label

# Shortened user agents, as the browsers of the four systems announce themselves.
CASES = [
    ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/140.0.0.0 Safari/537.36", "Chrome · Windows"),
    ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/140.0 Safari/537.36 Edg/140.0", "Edge · Windows"),
    ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Version/18.0 Safari/605.1.15", "Safari · Mac"),
    ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Version/18.0 Safari/604.1", "Safari · iPhone"),
    ("Mozilla/5.0 (Android 15; Mobile; rv:131.0) Gecko/131.0 Firefox/131.0", "Firefox · Android"),
    ("Mozilla/5.0 (X11; Linux x86_64) Firefox/131.0", "Firefox · Linux"),
    ("Mozilla/5.0 (Linux; Android 15) Chrome/140.0 Mobile Safari/537.36 OPR/90.0", "Opera · Android"),
    ("Mozilla/5.0 (Linux; Android 15) SamsungBrowser/27.0 Chrome/140.0", "Samsung Internet · Android"),
    ("Mozilla/5.0 (Linux; Android 15) Chrome/140.0 Mobile Safari/537.36 EdgA/140.0", "Edge · Android"),
    ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) CriOS/140.0 Safari/604.1", "Chrome · iPhone"),
    ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) FxiOS/131.0 Safari/605.1", "Firefox · iPhone"),
    ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) EdgiOS/140.0 Safari/604.1", "Edge · iPhone"),
]


@pytest.mark.parametrize(("user_agent", "expected"), CASES)
def test_a_browser_is_named_with_its_system(user_agent, expected):
    assert device_label(user_agent) == expected


@pytest.mark.parametrize("user_agent", [None, "", "curl/8.5.0"])
def test_nothing_recognisable_leaves_the_device_unnamed(user_agent):
    assert device_label(user_agent) is None


def test_only_the_system_still_names_the_device():
    assert device_label("Mozilla/5.0 (Windows NT 10.0)") == "Windows"


def test_a_very_long_agent_cannot_overflow_the_column():
    from services.portal.push._label import MAX_LENGTH

    label = device_label("Chrome/1 " + "Windows " * 200)
    assert label is not None
    assert len(label) <= MAX_LENGTH

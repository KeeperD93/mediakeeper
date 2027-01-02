"""The monitoring channel of a test, and the clock it is read at. The alerts are the real ones."""
import pytest

from services.monitoring import reset_debounce_state, webhook

MINUTE, HOUR, DAY = 60, 3600, 86400


class Channel:
    def __init__(self):
        self.now = 1000.0
        self.reachable = True
        self.told: list[dict] = []
        self.titles: list[str] = []
        self.told_at: list[float] = []

    async def receive(self, _url: str, payload: dict) -> bool:
        if not self.reachable:
            raise OSError("no network")
        embed = payload["embeds"][0]
        self.told_at.append(self.now)
        self.titles.append(embed["title"])
        self.told.append({field["name"]: field["value"] for field in embed["fields"]})
        return True

    def about(self, name: str) -> list[str]:
        return [alert[name] for alert in self.told if name in alert]


@pytest.fixture
def channel(monkeypatch):
    channel = Channel()
    monkeypatch.setenv("MK_DISCORD_ALERT_WEBHOOK", "https://discord.com/api/webhooks/1/x")
    monkeypatch.setattr(webhook, "send_discord_webhook", channel.receive)
    monkeypatch.setattr(webhook, "_now", lambda: channel.now)
    reset_debounce_state()
    yield channel
    reset_debounce_state()

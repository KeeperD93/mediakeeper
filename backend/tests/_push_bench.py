"""A clock the test sets, and phones that write down what they get: everything between a
line of the bell and the push service is the real code."""
from collections.abc import Coroutine
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from constants.push import SENT, VAPID_SUBJECT_SETTING
from models.portal.notification_settings import UserNotificationSettings
from models.portal.push_subscription import PushSubscription
from services.portal import notification_summary, notification_timing
from services.portal import notifications as bell
from services.portal.push import _dispatch, _messages, b64url_encode, ensure_keys
from services.settings._kv import set_settings_map


class PushBench:
    """``tell`` writes on the bell and lets it go out; ``time_goes_by`` runs what waits."""

    def __init__(self, db: AsyncSession, monkeypatch) -> None:
        self.db = db
        self.now = datetime(2026, 1, 15, 12, tzinfo=UTC)
        self.got: list[tuple[str, dict]] = []
        self.lasting: list[int | None] = []
        self._leaving: list[Coroutine] = []
        self._waiting: list[Coroutine] = []
        bench = self

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return bench.now

        async def sleep(delay: float) -> None:
            bench.now += timedelta(seconds=max(delay, 0))

        async def send(endpoint: str, *, payload: dict, expires_in: int | None, **_) -> str:
            bench.got.append((endpoint, payload))
            bench.lasting.append(expires_in)
            return SENT

        for module in (_dispatch, _messages, notification_summary, notification_timing):
            monkeypatch.setattr(module, "datetime", Clock)
        monkeypatch.setattr(_dispatch.asyncio, "sleep", sleep)
        monkeypatch.setattr(_dispatch, "send_to_device", send)
        monkeypatch.setattr(
            _dispatch, "AsyncSessionLocal", async_sessionmaker(db.bind, expire_on_commit=False)
        )
        monkeypatch.setattr(_dispatch, "safe_create_task", bench._start)

    def _start(self, coro: Coroutine, *, name: str, **_) -> None:
        (self._leaving if name == "portal.push.deliver" else self._waiting).append(coro)

    async def open(self) -> None:
        await ensure_keys(self.db)
        await set_settings_map(self.db, {VAPID_SUBJECT_SETTING: "mailto:admin@example.invalid"})
        await self.db.commit()

    async def give_phone(self, user_id: int, name: str, **settings) -> None:
        """One device for this member, and their notification settings if any is named."""
        self.db.add(PushSubscription(
            user_id=user_id, endpoint=f"https://push.example.net/{name}", device_label=name,
            p256dh=b64url_encode(b"\x04" + b"\x01" * 64), auth=b64url_encode(b"0123456789abcdef"),
        ))
        if settings:
            self.db.add(UserNotificationSettings(user_id=user_id, **settings))
        await self.db.commit()

    async def tell(self, user_id: int, kind: str, payload: dict | None = None) -> int:
        """Write one line on the bell, and let go what may. Its number."""
        line = await bell.create(self.db, user_id, kind, payload)
        line.created_at = self.now
        await self.db.commit()
        await self.let_go()
        return line.id

    async def let_go(self) -> None:
        while self._leaving:
            await self._leaving.pop(0)

    async def time_goes_by(self) -> None:
        """Every wait started so far comes to its end."""
        while self._waiting:
            await self._waiting.pop(0)

    def restart(self) -> None:
        """What this process was waiting for is gone."""
        while self._waiting:
            self._waiting.pop().close()

    @property
    def waits(self) -> int:
        return len(self._waiting)

    @property
    def bodies(self) -> list[str]:
        return [payload["body"] for _, payload in self.got]

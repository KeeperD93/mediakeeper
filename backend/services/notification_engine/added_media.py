"""Detection des new ajouts Emby + file queue + grouping + envoi.

A title leaves the queue once Discord took it, or refused it for good. While Discord does not
answer it stays there for a day, and each webhook hears of it once. The history has one line
for each: sent, refused, or given up after that day.
"""
import asyncio
import json
import logging
from collections.abc import Collection
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from core.database import engine
from core.webhooks import webhook_log_id
from services.discord import build_discord_payload, deliver_to_discord
from services.emby import _get_emby_config, fetch_item_by_id, get_latest_items
from services.settings import (
    get_notification_channel,
    get_setting,
    set_notification_channel,
    set_setting,
)

from ._classify import group_entries, promote_grouped_items
from ._common import _is_dnd, _parse_date
from ._log_writer import log_failed, log_sent

logger = logging.getLogger("mediakeeper.notifications")

# Quand Emby crée un item juste après le scan, ses metadata (Overview,
# ProductionYear, ProviderIds…) sont enrichies en arrière-plan et peuvent
# arriver quelques secondes après. On re-fetch l'item à chaque tick et on
# diffère la notif tant qu'elle est incomplète, dans la limite ci-dessous
# pour ne pas la perdre indéfiniment si Emby n'enrichit jamais (rare cas
# de fichier sans correspondance TMDB).
MAX_FETCH_RETRIES = 5

# How long an arrival is news: a title waits no longer for a Discord that does not answer, and
# those that came before are left out when the announcements are switched on again.
KEEP_TRYING_SECONDS = 86400
LAST_DATE_SETTING = "notifications.last_emby_date"
# The newest titles asked for at each pass, then how many when they are all new: more came at once.
_A_FEW, _MANY = 50, 500
# Announced of one pass, the episodes of a season counting for one. Beyond, a library was read
# again rather than filled, and a message that left cannot be taken back.
_MOST_AT_ONCE = 50
# Later than that, a date is not when a title arrived: that of a file, or a clock set wrong. Kept as
# the last one, it would hush every title until then.
_LONGEST_CLOCK_GAP = timedelta(days=1)


async def check_and_send_notifications():
    """Point d'entry du scheduler — called all les 60s."""
    async with AsyncSession(engine) as db:
        await _process_notifications(db)


async def _load_discord_config(db: AsyncSession):
    raw_config = await get_notification_channel(db, "discord")
    if not raw_config:
        return None
    try:
        config = json.loads(raw_config)
    except Exception:
        logger.error("[NOTIFICATIONS] Config Discord corrompue")
        return None
    if not config.get("enabled"):
        return None
    if not config.get("webhooks"):
        return None
    return config


async def _load_imgur_creds(db: AsyncSession) -> tuple[str, str]:
    raw_imgur = await get_notification_channel(db, "imgur")
    if not raw_imgur:
        return "", ""
    try:
        data = json.loads(raw_imgur)
        return data.get("client_id", ""), data.get("client_secret", "")
    except Exception:
        return "", ""


async def _load_rules(db: AsyncSession) -> dict:
    raw_rules = await get_notification_channel(db, "notif_rules")
    if not raw_rules:
        return {}
    try:
        return json.loads(raw_rules)
    except Exception:
        return {}


async def _detect_new_items(db: AsyncSession, now: datetime) -> tuple[list[dict], str]:
    """Compare DateCreated Emby with le last pointer saved. The new ones, and the pointer to save with
    them in the queue: saved apart, a stop between the two would lose them."""
    last_dt = _parse_date(await get_setting(db, LAST_DATE_SETTING) or "")
    if not last_dt or last_dt > now + _LONGEST_CLOCK_GAP:
        await set_setting(db, LAST_DATE_SETTING, now.isoformat())
        return [], ""
    last_dt = max(last_dt, now - timedelta(seconds=KEEP_TRYING_SECONDS))

    def arrived_since(items: list[dict] | None) -> list[tuple[datetime, dict]]:
        dated = [(_parse_date(item.get("DateCreated") or ""), item) for item in items or []]
        return [(at, item) for at, item in dated if at and last_dt < at <= now + _LONGEST_CLOCK_GAP]

    latest = await get_latest_items(db, limit=_A_FEW) or []
    new = arrived_since(latest)
    oldest = _parse_date(latest[-1].get("DateCreated") or "") if latest else None
    if len(latest) == _A_FEW and oldest and oldest > last_dt:
        # Without an answer none is taken: the date of the newest would leave out those not read yet.
        new = arrived_since(await get_latest_items(db, limit=_MANY))
    last_date = max((at for at, _ in new), default=last_dt).isoformat()
    return _the_newest(new) if len(new) > _MOST_AT_ONCE else [item for _, item in new], last_date


def _the_newest(new: list[tuple[datetime, dict]]) -> list[dict]:
    cards = group_entries([{"item": item, "at": at} for at, item in new])
    cards.sort(key=lambda card: max(entry["at"] for entry in card[1]), reverse=True)
    if len(cards) > _MOST_AT_ONCE:
        logger.warning("[NOTIFICATIONS] %s announcements at once, only the %s newest are made", len(cards), _MOST_AT_ONCE)
    return [entry["item"] for _, entries in cards[:_MOST_AT_ONCE] for entry in entries]


def _is_item_metadata_complete(item: dict) -> bool:
    """Heuristique pour décider si Emby a fini d'enrichir l'item.

    Pour un film, on attend Overview ET (ProductionYear OU PremiereDate)
    car ce sont les deux blocs principaux du payload Discord. Pour un
    épisode, l'Overview suffit — la série est déjà indexée et fournit le
    reste.
    """
    if not item.get("Overview"):
        return False
    if item.get("Type") == "Episode":
        return True
    return bool(item.get("ProductionYear")) or bool(item.get("PremiereDate"))


def _mark(webhook: dict) -> str | None:
    """What tells a webhook that hears of the additions from the others, without its secret."""
    if webhook.get("enabled", True) and webhook.get("events", {}).get("added"):
        return webhook_log_id(webhook.get("url") or "")
    return None


def _line_of_history(item: dict, webhook: dict) -> dict[str, str]:
    return {
        "event_type": f"added_{item.get('Type', 'Movie').lower()}",
        "webhook_name": webhook.get("name", ""),
        "title": item.get("SeriesName") or item.get("Name", ""),
        "message": item.get("Name", ""),
    }


async def _send_item(
    db, item, webhooks, emby_url, emby_api_key, imgur_id, imgur_secret, *,
    told: Collection[str] = (), silent: set[str] | None = None,
) -> tuple[set[str], bool]:
    """Send an item to every webhook enabled for 'added', but those ``told`` already. Returns those it is
    over with, and whether another still waits for it. ``silent``: those that do not answer, left alone
    until the next pass."""
    silent = set() if silent is None else silent
    over, is_owed = set(told), False
    for wh in webhooks:
        mark = _mark(wh)
        if not mark or mark in told:
            continue
        if mark in silent:
            is_owed = True
            continue
        line = _line_of_history(item, wh)
        try:
            payload = await build_discord_payload(
                item, wh, emby_url, emby_api_key, imgur_id, imgur_secret, db=db,
            )
            sent = await deliver_to_discord(wh.get("url"), payload)
            if sent is None:
                silent.add(mark)
                is_owed = True
            else:
                over.add(mark)
                if sent:
                    await log_sent(db, **line)
                    logger.info("[NOTIFICATIONS] History saved: %s (%s)", line["title"], line["event_type"])
                else:
                    logger.warning("[NOTIFICATIONS] Discord rejected delivery for %s (%s)", line["title"], line["event_type"])
                    await log_failed(db, **line, error="discord_rejected")
        except Exception as e:
            logger.error("[NOTIFICATIONS] Error envoi: %s", e)
            await log_failed(db, **line, error=str(e))
            over.add(mark)
        await asyncio.sleep(0.5)
    return over, is_owed


async def _give_up(db: AsyncSession, old: list[dict], webhooks: list[dict]) -> None:
    for item, entries in group_entries(old):
        for webhook in webhooks:
            mark = _mark(webhook)
            if mark and mark not in entries[0].get("told", ()):
                await log_failed(db, **_line_of_history(item, webhook), error="discord_unreachable")


async def _process_notifications(db: AsyncSession):
    config = await _load_discord_config(db)
    if not config:
        return
    webhooks = config.get("webhooks", [])

    emby_cfg = await _get_emby_config(db)
    if not emby_cfg:
        return
    emby_url, emby_api_key = emby_cfg

    imgur_id, imgur_secret = await _load_imgur_creds(db)
    rules = await _load_rules(db)

    now = datetime.now(timezone.utc)
    new_items, last_date = await _detect_new_items(db, now)

    queue_str = await get_notification_channel(db, "queue")
    queue = json.loads(queue_str) if queue_str else []

    for item in new_items:
        queue.append({"queued_at": now.timestamp(), "item": item, "retries": 0})

    if new_items:
        logger.info("[NOTIFICATIONS] %s new media en file queue", len(new_items))
        await set_notification_channel(db, "queue", json.dumps(queue), commit=False)
        await set_setting(db, LAST_DATE_SETTING, last_date)

    if await _is_dnd(db, rules):  # before Emby is asked about each of them, every minute of the night
        logger.info("[NOTIFICATIONS] DND active — media additions not sent")
        return

    queue, old = _split_by_age(queue, now)
    await _give_up(db, old, webhooks)
    ready, remaining_queue = await _ready_entries(db, queue, now, max(0, int(config.get("delay", 10))))
    await _announce(db, ready, remaining_queue, webhooks, (emby_url, emby_api_key, imgur_id, imgur_secret))

    await db.commit()
    await set_notification_channel(db, "queue", json.dumps(remaining_queue))


def _split_by_age(queue: list[dict], now: datetime) -> tuple[list[dict], list[dict]]:
    """Those that are still news, then those that are not any more."""
    oldest = now.timestamp() - KEEP_TRYING_SECONDS
    return [q for q in queue if q["queued_at"] > oldest], [q for q in queue if q["queued_at"] <= oldest]


async def _ready_entries(
    db: AsyncSession, queue: list[dict], now: datetime, delay_seconds: int,
) -> tuple[list[dict], list[dict]]:
    """The entries to announce now, then those that wait."""
    ready_queue_entries: list[dict] = []
    remaining_queue: list[dict] = []

    for q in queue:
        if 0 <= now.timestamp() - q["queued_at"] < delay_seconds:  # queued later than now, the clock was ahead
            remaining_queue.append(q)
            continue
        if q.get("late"):  # Complete since its first try: Discord alone is waited for.
            ready_queue_entries.append(q)
            continue

        item = q["item"]
        retries = q.get("retries", 0)

        # Re-fetch pour récupérer la version Emby la plus à jour (Emby
        # finit souvent d'enrichir après notre première détection).
        fresh = await fetch_item_by_id(db, item.get("Id"))
        if fresh:
            item = fresh

        if _is_item_metadata_complete(item) or retries >= MAX_FETCH_RETRIES:
            if not _is_item_metadata_complete(item):
                logger.warning(
                    "[NOTIFICATIONS] %s sent with incomplete metadata after %s retries",
                    item.get("Name"), retries,
                )
            ready_queue_entries.append({**q, "item": item})
        else:
            logger.info(
                "[NOTIFICATIONS] %s metadata incomplete — defer (retry %s/%s)",
                item.get("Name"), retries + 1, MAX_FETCH_RETRIES,
            )
            remaining_queue.append({**q, "item": item, "retries": retries + 1})
    return ready_queue_entries, remaining_queue


async def _announce(
    db: AsyncSession, ready: list[dict], remaining_queue: list[dict],
    webhooks: list[dict], services: tuple[str, str, str, str],
) -> None:
    """Send them, and put in ``remaining_queue`` those that still wait for a webhook."""
    announced = group_entries(ready)
    listening, silent = {mark for webhook in webhooks if (mark := _mark(webhook))}, set[str]()
    for place, (item, entries) in enumerate(announced, 1):
        if not listening <= silent:  # Emby is asked nothing about what cannot leave
            await promote_grouped_items([item], db)
        told, is_owed = await _send_item(
            db, item, webhooks, *services, told=entries[0].get("told", ()), silent=silent,
        )
        if is_owed:
            remaining_queue.extend({**entry, "told": sorted(told), "late": True} for entry in entries)
        # After each one: whatever stops the pass, what Discord took is never sent again.
        to_come = [entry for _, later in announced[place:] for entry in later]
        await set_notification_channel(db, "queue", json.dumps(remaining_queue + to_come))

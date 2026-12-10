"""Request logic for the Worker. No `workers` import, so it is unit-testable."""

from __future__ import annotations

import logging
import time
from collections import deque
from typing import Any
from urllib.parse import urlsplit

from storage import D1Store, Group

from app.api.errors import RubikaError
from app.api.models import parse_inline, parse_update
from app.config import Config
from app.handlers.bot import Bot

log = logging.getLogger(__name__)

WEBHOOK_META_KEY = "webhook_url"

# Per-isolate cache: after one successful registration no D1 read is needed.
_REGISTERED: set[str] = set()


class WorkerBot(Bot):
    """Bot whose anti-spam window lives in D1.

    Isolate memory does not survive between requests, so the window is loaded
    before an update and saved after it. Times are wall-clock seconds.
    """

    def flooded(self, chat_id: str, user_id: str, group: Group) -> bool:
        key = (chat_id, user_id)
        now = time.time()
        bucket = self._flood.setdefault(key, deque())
        while bucket and now - bucket[0] > group.spam_window:
            bucket.popleft()
        bucket.append(now)
        return len(bucket) > group.spam_max

    async def load_flood(self, chat_id: str, user_id: str) -> None:
        # One hour back is enough; `flooded()` prunes to the group window.
        stamps = await self.db.flood_times(chat_id, user_id, time.time() - 3600)
        self._flood[(chat_id, user_id)] = deque(stamps)

    async def save_flood(self, chat_id: str, user_id: str) -> None:
        stamps = list(self._flood.get((chat_id, user_id), ()))
        await self.db.save_flood(chat_id, user_id, stamps)


def request_origin(url: str, override: str | None = None) -> str | None:
    """Public base URL of this Worker: the override, else the request host."""
    value = (override or "").strip()
    if value:
        return value.rstrip("/")
    parts = urlsplit(url)
    if not parts.scheme or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}"


def build_config(token: str, origin: str | None, owner_ids: str = "") -> Config:
    owners = frozenset(part.strip() for part in owner_ids.split(",") if part.strip())
    return Config(
        bot_token=token,
        webhook_url=origin,
        db_path=":memory:",
        log_level="INFO",
        send_rate=20.0,
        owner_ids=owners,
    )


async def ensure_webhook(store: D1Store, api: Any, origin: str | None) -> str | None:
    """Register both Rubika endpoints for this origin, once."""
    if not origin:
        return None
    target = f"{origin}/webhook"
    if target in _REGISTERED:
        return target
    if await store.meta_get(WEBHOOK_META_KEY) == target:
        _REGISTERED.add(target)
        return target
    try:
        await api.update_endpoint(target, "ReceiveUpdate")
        await api.update_endpoint(f"{origin}/webhook/inline", "ReceiveInlineMessage")
    except RubikaError as exc:
        # The Rubika message (bad token, unknown method) is the useful part.
        log.warning("webhook registration failed: %s", exc)
        return None
    await store.meta_set(WEBHOOK_META_KEY, target)
    _REGISTERED.add(target)
    return target


async def _store_ready(store: D1Store) -> None:
    try:
        await store.ensure_schema()
    except Exception:  # noqa: BLE001 - a bad database must not break the reply
        log.exception("schema setup failed")


async def handle_webhook(
    store: D1Store,
    api: Any,
    token: str,
    body: Any,
    url: str,
    *,
    override: str | None = None,
    owner_ids: str = "",
) -> None:
    """Do the work for one ReceiveUpdate body after Rubika already got its 200."""
    await _store_ready(store)
    origin = request_origin(url, override)
    await ensure_webhook(store, api, origin)
    update = parse_update(body)
    if update is None:
        log.warning("unusable update body")
        return
    log.info("update type=%s chat=%s", update.type, update.chat_id)
    bot = WorkerBot(api, store, build_config(token, origin, owner_ids))
    sender = update.message.sender_id if update.message else ""
    if sender:
        await bot.load_flood(update.chat_id, sender)
    await bot.handle_update(update)
    if sender:
        await bot.save_flood(update.chat_id, sender)


async def handle_inline(
    store: D1Store,
    api: Any,
    token: str,
    body: Any,
    url: str,
    *,
    override: str | None = None,
    owner_ids: str = "",
) -> None:
    """Do the work for one ReceiveInlineMessage body (panel buttons)."""
    await _store_ready(store)
    origin = request_origin(url, override)
    await ensure_webhook(store, api, origin)
    inline = parse_inline(body)
    if inline is None:
        return
    bot = WorkerBot(api, store, build_config(token, origin, owner_ids))
    await bot.handle_inline(inline)


async def register_only(
    store: D1Store,
    api: Any,
    url: str,
    *,
    override: str | None = None,
) -> None:
    """Register the webhook when someone opens /health, before Rubika calls us."""
    await _store_ready(store)
    await ensure_webhook(store, api, request_origin(url, override))


async def register_and_report(
    store: D1Store,
    api: Any,
    url: str,
    *,
    token_set: bool,
    override: str | None = None,
) -> dict[str, Any]:
    """Same as `register_only`, but returns what happened for `/health`.

    No secret is returned: only whether BOT_TOKEN exists and which URL is set.
    """
    await _store_ready(store)
    origin = request_origin(url, override)
    target = await ensure_webhook(store, api, origin)
    return {"token_set": token_set, "webhook": target, "registered": bool(target)}


async def sweep_mutes(store: D1Store, api: Any, *, override: str | None = None) -> int:
    """Cron job: clear expired mutes and free the members (max 20 per run)."""
    await _store_ready(store)
    await ensure_webhook(store, api, request_origin("", override))
    rows = await store.expired_mutes(int(time.time()))
    for chat_id, user_id in rows:
        await store.unmute(chat_id, user_id)
        try:
            await api.unban_member(chat_id, user_id)
        except RubikaError:
            log.warning("auto-unmute failed")
    return len(rows)

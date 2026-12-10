"""The Bot: routing, admin checks, and shared actions."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from typing import TYPE_CHECKING, Any

from app.api.errors import RubikaError
from app.api.models import InlineMessage, Message, Update
from app.config import Config
from app.handlers import commands, moderation, panel, welcome

if TYPE_CHECKING:
    # Only for annotations: the Worker has neither httpx nor aiosqlite.
    from app.api.client import RubikaAPI
    from app.storage.db import Database, Group

log = logging.getLogger(__name__)

ADMIN_CACHE_SECONDS = 30.0
CHAT_TYPE_SECONDS = 3600.0
RECENT_LIMIT = 200
NOTICE_COOLDOWN = 60.0


class Bot:
    def __init__(self, api: RubikaAPI, db: Database, config: Config) -> None:
        self.api = api
        self.db = db
        self.config = config
        self._flood: dict[tuple[str, str], deque[float]] = {}
        self._recent: dict[str, deque[tuple[str, str]]] = {}
        self._chat_types: dict[str, tuple[bool, float]] = {}
        self._admin_cache: dict[tuple[str, str], tuple[bool, float]] = {}
        self._notice_at: dict[str, float] = {}
        self._background: set[asyncio.Task] = set()

    # -- entry points ----------------------------------------------------
    async def handle_update(self, update: Update) -> None:
        try:
            if update.type in ("NewMessage", "UpdatedMessage") and update.message:
                await self._on_message(update.chat_id, update.message)
            elif update.type == "EventData" and update.event_type == "BotJoined":
                await self.send(
                    update.chat_id,
                    "\U0001f916 \u0631\u0628\u0627\u062a \u0645\u062f\u06cc\u0631\u06cc\u062a \u06af\u0631\u0648\u0647 \u0641\u0639\u0627\u0644 \u0634\u062f.\n\u0628\u0631\u0627\u06cc \u062f\u06cc\u062f\u0646 \u062a\u0646\u0638\u06cc\u0645\u0627\u062a /panel \u0631\u0627 \u0628\u0641\u0631\u0633\u062a\u06cc\u062f.",
                )
        except Exception:  # noqa: BLE001 - a bad update must never stop the bot
            log.exception("update handler failed", extra={"chat_id": update.chat_id})

    async def handle_inline(self, inline: InlineMessage) -> None:
        try:
            await panel.on_button(self, inline)
        except Exception:  # noqa: BLE001
            log.exception("inline handler failed", extra={"chat_id": inline.chat_id})

    async def _on_message(self, chat_id: str, msg: Message) -> None:
        if msg.sender_type.lower() == "bot" or not msg.sender_id:
            return
        is_group = await self.is_group(chat_id, msg.sender_id)
        if not is_group:
            if msg.text.strip().startswith("/"):
                await self.send(chat_id, "\u0627\u06cc\u0646 \u0631\u0628\u0627\u062a \u0628\u0631\u0627\u06cc \u0645\u062f\u06cc\u0631\u06cc\u062a \u06af\u0631\u0648\u0647 \u0627\u0633\u062a. \u0622\u0646 \u0631\u0627 \u0628\u0647 \u06af\u0631\u0648\u0647 \u0627\u0636\u0627\u0641\u0647 \u06a9\u0646\u06cc\u062f.")
            return

        self._remember(chat_id, msg)
        await welcome.maybe_welcome(self, chat_id, msg)

        text = msg.text.strip()
        if text.startswith("/"):
            await self._on_command(chat_id, msg, text)
            return

        if await self.is_admin(chat_id, msg.sender_id):
            return
        group = await self.db.get_group(chat_id)
        await moderation.check(self, chat_id, msg, group)

    async def _on_command(self, chat_id: str, msg: Message, text: str) -> None:
        parts = text.split()
        name = parts[0][1:].split("@", 1)[0].strip().lower()
        command = commands.ALIASES.get(name)
        if command is None:
            return
        await commands.run(self, chat_id, msg, command, parts[1:])

    # -- identity --------------------------------------------------------
    async def is_group(self, chat_id: str, sender_id: str) -> bool:
        cached = self._chat_types.get(chat_id)
        if cached and cached[1] > time.monotonic():
            return cached[0]
        guess = chat_id != sender_id
        self._chat_types[chat_id] = (guess, time.monotonic() + 30)
        self._spawn(self._refresh_chat_type(chat_id))
        return guess

    async def _refresh_chat_type(self, chat_id: str) -> None:
        try:
            chat = await self.api.get_chat(chat_id)
        except RubikaError:
            return
        info = chat.get("chat") if isinstance(chat.get("chat"), dict) else chat
        chat_type = str(info.get("chat_type", "")).lower()
        if chat_type:
            self._chat_types[chat_id] = (
                chat_type == "group",
                time.monotonic() + CHAT_TYPE_SECONDS,
            )

    async def is_admin(self, chat_id: str, user_id: str) -> bool:
        if user_id in self.config.owner_ids:
            return True
        key = (chat_id, user_id)
        now = time.monotonic()
        cached = self._admin_cache.get(key)
        if cached and cached[1] > now:
            return cached[0]
        result = await self.db.is_admin(chat_id, user_id)
        self._admin_cache[key] = (result, now + ADMIN_CACHE_SECONDS)
        return result

    async def grant_admin(self, chat_id: str, user_id: str) -> None:
        await self.db.add_admin(chat_id, user_id)
        self._admin_cache[(chat_id, user_id)] = (True, time.monotonic() + ADMIN_CACHE_SECONDS)

    async def require_admin(self, chat_id: str, msg: Message, *, bootstrap: bool = False) -> bool:
        if await self.is_admin(chat_id, msg.sender_id):
            return True
        if bootstrap and not await self.db.list_admins(chat_id):
            await self.grant_admin(chat_id, msg.sender_id)
            log.info("bootstrap admin", extra={"chat_id": chat_id, "user_id": msg.sender_id})
            return True
        await self.reply(chat_id, msg, "\u26d4 \u0641\u0642\u0637 \u0645\u062f\u06cc\u0631\u0627\u0646 \u06af\u0631\u0648\u0647 \u0645\u06cc\u200c\u062a\u0648\u0627\u0646\u0646\u062f \u0627\u0632 \u0627\u06cc\u0646 \u062f\u0633\u062a\u0648\u0631 \u0627\u0633\u062a\u0641\u0627\u062f\u0647 \u06a9\u0646\u0646\u062f.")
        return False

    def _spawn(self, coro: Any) -> None:
        task = asyncio.create_task(coro)
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    # -- message memory --------------------------------------------------
    def _remember(self, chat_id: str, msg: Message) -> None:
        bucket = self._recent.setdefault(chat_id, deque(maxlen=RECENT_LIMIT))
        bucket.append((msg.message_id, msg.sender_id))
        if len(self._recent) > 2000:
            for key in list(self._recent)[:1000]:
                if not self._recent[key]:
                    self._recent.pop(key, None)

    def recent_sender(self, chat_id: str, message_id: str) -> str | None:
        for stored_id, sender_id in reversed(self._recent.get(chat_id, deque())):
            if stored_id == message_id:
                return sender_id
        return None

    def flooded(self, chat_id: str, user_id: str, group: Group) -> bool:
        key = (chat_id, user_id)
        now = time.monotonic()
        bucket = self._flood.setdefault(key, deque())
        while bucket and now - bucket[0] > group.spam_window:
            bucket.popleft()
        bucket.append(now)
        return len(bucket) > group.spam_max

    def reset_flood(self, chat_id: str, user_id: str) -> None:
        self._flood.pop((chat_id, user_id), None)

    # -- actions ---------------------------------------------------------
    async def send(
        self,
        chat_id: str,
        text: str,
        *,
        reply_to: str | None = None,
        inline_keypad: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        try:
            await self.api.send_message(
                chat_id, text, reply_to=reply_to, inline_keypad=inline_keypad, metadata=metadata
            )
        except RubikaError as exc:
            log.warning("send failed", extra={"chat_id": chat_id}, exc_info=exc)

    async def reply(self, chat_id: str, msg: Message, text: str) -> None:
        await self.send(chat_id, text, reply_to=msg.message_id)

    async def delete(self, chat_id: str, message_id: str) -> bool:
        try:
            await self.api.delete_message(chat_id, message_id)
            return True
        except RubikaError as exc:
            log.warning("delete failed", extra={"chat_id": chat_id}, exc_info=exc)
            return False

    async def notice(self, chat_id: str, text: str) -> None:
        """A short notice, at most once per minute per chat."""
        now = time.monotonic()
        if now - self._notice_at.get(chat_id, 0.0) < NOTICE_COOLDOWN:
            return
        self._notice_at[chat_id] = now
        await self.send(chat_id, text)

    async def ban(self, chat_id: str, user_id: str) -> bool:
        try:
            await self.api.ban_member(chat_id, user_id)
        except RubikaError as exc:
            log.warning("ban failed", extra={"chat_id": chat_id}, exc_info=exc)
            return False
        await self.db.ban(chat_id, user_id)
        await self.db.unmute(chat_id, user_id)
        return True

    async def unban(self, chat_id: str, user_id: str) -> bool:
        try:
            await self.api.unban_member(chat_id, user_id)
        except RubikaError as exc:
            log.warning("unban failed", extra={"chat_id": chat_id}, exc_info=exc)
            return False
        await self.db.unban(chat_id, user_id)
        return True

    async def mute(self, chat_id: str, user_id: str, minutes: int, *, reason: str = "") -> bool:
        """Mute = temporary ban, because the official API has no mute method."""
        until = int(time.time()) + minutes * 60
        await self.db.mute(chat_id, user_id, until)
        self.reset_flood(chat_id, user_id)
        try:
            await self.api.ban_member(chat_id, user_id)
        except RubikaError as exc:
            log.warning("mute (temp ban) failed", extra={"chat_id": chat_id}, exc_info=exc)
            return False
        note = f"\U0001f507 \u06a9\u0627\u0631\u0628\u0631 {user_id} \u0628\u0647 \u0645\u062f\u062a {minutes} \u062f\u0642\u06cc\u0642\u0647 \u0633\u06a9\u0648\u062a \u0634\u062f."
        if reason:
            note += f"\n\u062f\u0644\u06cc\u0644: {reason}"
        note += "\n(\u0631\u0648\u0628\u06cc\u06a9\u0627 \u0645\u062a\u062f \u0633\u06a9\u0648\u062a \u0646\u062f\u0627\u0631\u062f\u061b \u06a9\u0627\u0631\u0628\u0631 \u0645\u0648\u0642\u062a\u0627\u064b \u0627\u0632 \u06af\u0631\u0648\u0647 \u062e\u0627\u0631\u062c \u0648 \u0633\u067e\u0633 \u0628\u0631\u06af\u0631\u062f\u0627\u0646\u062f\u0647 \u0645\u06cc\u200c\u0634\u0648\u062f.)"
        await self.send(chat_id, note)
        return True

    async def warn(self, chat_id: str, user_id: str, reason: str) -> int:
        group = await self.db.get_group(chat_id)
        count = await self.db.add_warning(chat_id, user_id)
        if count >= group.warn_limit:
            await self.db.reset_warnings(chat_id, user_id)
            if group.warn_action == "ban":
                await self.ban(chat_id, user_id)
                await self.send(
                    chat_id,
                    f"\u26d4 \u06a9\u0627\u0631\u0628\u0631 {user_id} \u0628\u0647 \u062f\u0644\u06cc\u0644 {group.warn_limit} \u0627\u062e\u0637\u0627\u0631 \u0645\u0633\u062f\u0648\u062f \u0634\u062f.",
                )
            else:
                await self.mute(chat_id, user_id, group.mute_minutes, reason="\u0631\u0633\u06cc\u062f\u0646 \u0628\u0647 \u062d\u062f \u0627\u062e\u0637\u0627\u0631")
            return count
        await self.send(
            chat_id, f"\u26a0\ufe0f \u0627\u062e\u0637\u0627\u0631 {count}/{group.warn_limit}\n{reason}\n\u06a9\u0627\u0631\u0628\u0631: {user_id}"
        )
        return count

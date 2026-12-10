"""Rubika Bot API client for the Worker.

Outbound calls go through an injected transport (the platform `fetch` in
production), so there is no httpx and no socket code in the Worker bundle.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

from app.api.errors import RubikaError

DEFAULT_BASE = "https://botapi.rubika.ir/v3"

Transport = Callable[[str, dict[str, Any]], Awaitable[tuple[int, str]]]


class WorkerRubikaAPI:
    """The methods `app.handlers.bot.Bot` calls, with no send queue.

    A Worker request is short, so each call is one POST with no retry loop.
    """

    def __init__(
        self,
        token: str,
        *,
        transport: Transport,
        base: str = DEFAULT_BASE,
    ) -> None:
        self._url = f"{base.rstrip('/')}/{token}"
        self._transport = transport

    async def call(self, method: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        status, text = await self._transport(f"{self._url}/{method}", payload or {})
        try:
            body = json.loads(text) if text else {}
        except ValueError:
            raise RubikaError(method, f"bad JSON (HTTP {status})") from None
        data = body if isinstance(body, dict) else {}
        state = str(data.get("status", "OK")).upper()
        if state != "OK":
            raise RubikaError(method, str(data.get("message") or state), state)
        result = data.get("data")
        return result if isinstance(result, dict) else {}

    # -- methods ---------------------------------------------------------
    async def get_me(self) -> dict[str, Any]:
        return await self.call("getMe")

    async def get_chat(self, chat_id: str) -> dict[str, Any]:
        return await self.call("getChat", {"chat_id": chat_id})

    async def update_endpoint(self, url: str, endpoint_type: str) -> dict[str, Any]:
        payload = {"url": url, "type": endpoint_type}
        try:
            return await self.call("updateBotEndpoints", payload)
        except RubikaError as exc:
            if exc.status is None or "method" in exc.message.lower():
                return await self.call("updateBotEndpoint", payload)
            raise

    async def send_message(
        self,
        chat_id: str,
        text: str,
        *,
        reply_to: str | None = None,
        inline_keypad: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> str | None:
        payload: dict[str, Any] = {"chat_id": chat_id, "text": text}
        if reply_to:
            payload["reply_to_message_id"] = reply_to
        if inline_keypad:
            payload["inline_keypad"] = inline_keypad
        if metadata:
            payload["metadata"] = metadata
        data = await self.call("sendMessage", payload)
        message_id = data.get("message_id")
        return str(message_id) if message_id else None

    async def delete_message(self, chat_id: str, message_id: str) -> None:
        await self.call("deleteMessage", {"chat_id": chat_id, "message_id": message_id})

    async def ban_member(self, chat_id: str, user_id: str) -> None:
        await self.call("banChatMember", {"chat_id": chat_id, "user_id": user_id})

    async def unban_member(self, chat_id: str, user_id: str) -> None:
        await self.call("unbanChatMember", {"chat_id": chat_id, "user_id": user_id})

    async def edit_message_text(self, chat_id: str, message_id: str, text: str) -> None:
        await self.call(
            "editMessageText",
            {"chat_id": chat_id, "message_id": message_id, "text": text},
        )

    async def edit_inline_keypad(
        self, chat_id: str, message_id: str, keypad: dict[str, Any]
    ) -> None:
        await self.call(
            "editInlineKeypad",
            {"chat_id": chat_id, "message_id": message_id, "inline_keypad": keypad},
        )

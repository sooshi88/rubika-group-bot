"""Async Rubika Bot API client: retry with backoff + rate-limited send queue."""

from __future__ import annotations

import asyncio
import logging
import random
from typing import Any

import httpx

log = logging.getLogger(__name__)

RETRY_STATUS = {429, 500, 502, 503, 504}


class RubikaError(Exception):
    """An API call failed. `method` and `status` help with logging."""

    def __init__(self, method: str, message: str, status: str | None = None) -> None:
        super().__init__(f"{method}: {message}")
        self.method = method
        self.message = message
        self.status = status


class RubikaAPI:
    def __init__(
        self,
        token: str,
        *,
        base: str = "https://botapi.rubika.ir/v3",
        send_rate: float = 20.0,
        timeout: float = 10.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base = f"{base}/{token}"
        self._interval = 1.0 / send_rate if send_rate > 0 else 0.0
        self._client = client or httpx.AsyncClient(timeout=timeout)
        self._queue: asyncio.Queue[tuple[str, dict[str, Any], asyncio.Future]] = asyncio.Queue()
        self._worker: asyncio.Task | None = None

    async def start(self) -> None:
        if self._worker is None:
            self._worker = asyncio.create_task(self._sender(), name="rubika-sender")

    async def close(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
            try:
                await self._worker
            except asyncio.CancelledError:
                pass
            self._worker = None
        await self._client.aclose()

    # -- transport -------------------------------------------------------
    async def call(self, method: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Direct call with retry. Raises RubikaError."""
        url = f"{self._base}/{method}"
        last: Exception | None = None
        for attempt in range(3):
            try:
                response = await self._client.post(url, json=payload or {})
            except httpx.HTTPError as exc:
                last = RubikaError(method, f"network error: {exc}")
            else:
                if response.status_code in RETRY_STATUS:
                    last = RubikaError(method, f"HTTP {response.status_code}")
                else:
                    try:
                        body = response.json()
                    except ValueError:
                        raise RubikaError(
                            method, f"bad JSON (HTTP {response.status_code})"
                        ) from None
                    data = body if isinstance(body, dict) else {}
                    status = str(data.get("status", "OK")).upper()
                    if status == "OK":
                        result = data.get("data")
                        return result if isinstance(result, dict) else {}
                    raise RubikaError(method, str(data.get("message") or status), status)
            if attempt < 2:
                delay = min(0.5 * (2**attempt), 4.0) * (0.6 + random.random())
                await asyncio.sleep(delay)
        raise last or RubikaError(method, "unknown failure")

    async def _enqueue(self, method: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Queue a write call so we never exceed the platform rate limit."""
        loop = asyncio.get_running_loop()
        future: asyncio.Future = loop.create_future()
        await self._queue.put((method, payload, future))
        return await future

    async def _sender(self) -> None:
        while True:
            method, payload, future = await self._queue.get()
            try:
                if not future.done():
                    future.set_result(await self.call(method, payload))
            except asyncio.CancelledError:
                if not future.done():
                    future.cancel()
                raise
            except Exception as exc:  # noqa: BLE001 - never kill the worker
                log.warning("api call failed", extra={"method": method}, exc_info=exc)
                if not future.done():
                    future.set_exception(exc)
            finally:
                self._queue.task_done()
            if self._interval:
                await asyncio.sleep(self._interval)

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
        data = await self._enqueue("sendMessage", payload)
        message_id = data.get("message_id")
        return str(message_id) if message_id else None

    async def delete_message(self, chat_id: str, message_id: str) -> None:
        await self._enqueue("deleteMessage", {"chat_id": chat_id, "message_id": message_id})

    async def ban_member(self, chat_id: str, user_id: str) -> None:
        await self._enqueue("banChatMember", {"chat_id": chat_id, "user_id": user_id})

    async def unban_member(self, chat_id: str, user_id: str) -> None:
        await self._enqueue("unbanChatMember", {"chat_id": chat_id, "user_id": user_id})

    async def edit_message_text(self, chat_id: str, message_id: str, text: str) -> None:
        await self._enqueue(
            "editMessageText",
            {"chat_id": chat_id, "message_id": message_id, "text": text},
        )

    async def edit_inline_keypad(
        self, chat_id: str, message_id: str, keypad: dict[str, Any]
    ) -> None:
        await self._enqueue(
            "editInlineKeypad",
            {"chat_id": chat_id, "message_id": message_id, "inline_keypad": keypad},
        )

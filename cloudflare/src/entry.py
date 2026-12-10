"""Cloudflare Worker entry point.

Routes:
    POST /webhook         Rubika ReceiveUpdate
    POST /webhook/inline  Rubika ReceiveInlineMessage
    GET  /health          small JSON, also registers the webhook
    GET  /                 short text for a human

The work is awaited before the reply goes out: `ctx.waitUntil` with a Python
coroutine does nothing in the Workers runtime, so background work silently
never ran and the bot never answered.
"""

from __future__ import annotations

import json
import logging
from urllib.parse import urlsplit

import rubika_api
import storage
import worker
from workers import Response, WorkerEntrypoint, fetch

log = logging.getLogger(__name__)

_INDEX_TEXT = "ربات مدیریت گروه روبیکا زنده است. وضعیت: /health"
_STORE: storage.D1Store | None = None


async def _transport(url: str, body: dict) -> tuple[int, str]:
    response = await fetch(
        url,
        method="POST",
        headers={"content-type": "application/json"},
        body=json.dumps(body),
    )
    return int(response.status), await response.text()


def _var(env: object, name: str) -> str:
    value = getattr(env, name, None)
    return value if isinstance(value, str) else ""


class Default(WorkerEntrypoint):
    def _store(self) -> storage.D1Store:
        # One store per Worker instance, so the schema is created only once.
        global _STORE
        if _STORE is None:
            _STORE = storage.D1Store(self.env.DB)
        return _STORE

    def _api(self) -> rubika_api.WorkerRubikaAPI:
        return rubika_api.WorkerRubikaAPI(_var(self.env, "BOT_TOKEN"), transport=_transport)

    async def fetch(self, request: object) -> Response:
        url = str(getattr(request, "url", ""))
        path = urlsplit(url).path.rstrip("/") or "/"
        if path == "/health":
            try:
                await worker.register_only(
                    self._store(), self._api(), url, override=_var(self.env, "WEBHOOK_URL")
                )
            except Exception:  # noqa: BLE001 - health must always answer
                log.exception("webhook registration failed")
            return Response.json({"status": "ok", "service": "rubika-group-bot"})
        if path in ("/webhook", "/webhook/inline"):
            return await self._webhook(request, url, path)
        return Response(_INDEX_TEXT)

    async def _webhook(self, request: object, url: str, path: str) -> Response:
        try:
            body = await request.json()  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001 - a bad body must still get a 200
            body = None
        token = _var(self.env, "BOT_TOKEN")
        store = self._store()
        api = self._api()
        override = _var(self.env, "WEBHOOK_URL")
        owners = _var(self.env, "OWNER_ID")
        try:
            if path == "/webhook/inline":
                await worker.handle_inline(
                    store, api, token, body, url, override=override, owner_ids=owners
                )
            else:
                await worker.handle_webhook(
                    store, api, token, body, url, override=override, owner_ids=owners
                )
        except Exception:  # noqa: BLE001 - Rubika must always get its 200
            log.exception("webhook work failed")
        return Response.json({"status": "OK"})

    async def scheduled(self, controller: object, env: object, ctx: object) -> None:
        try:
            await worker.sweep_mutes(
                self._store(), self._api(), override=_var(self.env, "WEBHOOK_URL")
            )
        except Exception:  # noqa: BLE001 - a failed sweep must not crash the cron
            log.exception("mute sweep failed")

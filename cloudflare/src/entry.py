"""Cloudflare Worker entry point.

Routes:
    POST /webhook         Rubika ReceiveUpdate      -> 200 at once, work after
    POST /webhook/inline  Rubika ReceiveInlineMessage
    GET  /health          small JSON, also registers the webhook
    GET  /                short text for a human

Secrets and bindings come from `self.env`: BOT_TOKEN (secret), DB (D1),
optional WEBHOOK_URL and OWNER_ID vars.
"""

from __future__ import annotations

import json
import logging
from typing import Any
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
    def _store(self, env: object | None = None) -> storage.D1Store:
        # One store per Worker instance, so the schema is created only once.
        global _STORE
        if _STORE is None:
            _STORE = storage.D1Store(self._env(env).DB)
        return _STORE

    def _api(self, env: object | None = None) -> rubika_api.WorkerRubikaAPI:
        return rubika_api.WorkerRubikaAPI(
            _var(self._env(env), "BOT_TOKEN"), transport=_transport
        )

    def _env(self, env: object | None = None) -> Any:
        return env if env is not None else self.env

    async def fetch(self, request: object) -> Response:
        url = str(getattr(request, "url", ""))
        path = urlsplit(url).path.rstrip("/") or "/"
        if path == "/health":
            # Await the registration: /health is the one place a human looks,
            # so the answer must say if Rubika really accepted the webhook.
            report = await worker.register_and_report(
                self._store(),
                self._api(),
                url,
                token_set=bool(_var(self.env, "BOT_TOKEN")),
                override=_var(self.env, "WEBHOOK_URL"),
            )
            return Response.json({"status": "ok", "service": "rubika-group-bot", **report})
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
        if path == "/webhook/inline":
            self.ctx.waitUntil(
                worker.handle_inline(
                    store, api, token, body, url, override=override, owner_ids=owners
                )
            )
        else:
            self.ctx.waitUntil(
                worker.handle_webhook(
                    store, api, token, body, url, override=override, owner_ids=owners
                )
            )
        return Response.json({"status": "OK"})

    async def scheduled(
        self, controller: object = None, env: object = None, ctx: object = None
    ) -> None:
        # A cron event has no `ctx` here (the runtime passes None), so `waitUntil`
        # is missing. Await the sweep instead: a cron run has its own time budget.
        active = self._env(env)
        await worker.sweep_mutes(
            self._store(active), self._api(active), override=_var(active, "WEBHOOK_URL")
        )

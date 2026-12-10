"""Cloudflare Worker entry point.

Routes:
    POST /webhook         Rubika ReceiveUpdate
    POST /webhook/inline  Rubika ReceiveInlineMessage
    GET  /health          small JSON with a database probe
    GET  /                 short text for a human

`ctx.waitUntil` does nothing with a Python coroutine in this runtime, so the
work is awaited before the reply goes out. A failed request returns the error
text in the JSON body so it can be read from a browser.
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


def _plain(value: object) -> str:
    """A JS value from `env` as a Python str.

    A secret reaches Python as a proxy object, not as a plain str, so a
    `isinstance` check drops it and the token reads as empty.
    """
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return str(value)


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
    if value is None:
        try:
            value = env[name]  # type: ignore[index]
        except Exception:  # noqa: BLE001
            return ""
    return _plain(value)


def _err(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"[:500]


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
            raw = getattr(self.env, "BOT_TOKEN", None)
            report: dict[str, object] = {
                "status": "ok",
                "service": "rubika-group-bot",
                "token_len": len(_var(self.env, "BOT_TOKEN")),
                "token_kind": type(raw).__name__ if raw is not None else "missing",
            }
            store = self._store()
            try:
                await store.ensure_schema()
                await store.meta_get("health_probe")
                report["db"] = "ok"
            except Exception as exc:  # noqa: BLE001 - report, never crash
                report["db"] = _err(exc)
            try:
                await worker.register_only(
                    store, self._api(), url, override=_var(self.env, "WEBHOOK_URL")
                )
            except Exception as exc:  # noqa: BLE001
                report["webhook"] = _err(exc)
            return Response.json(report)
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
        reply: dict[str, object] = {"status": "OK"}
        try:
            if path == "/webhook/inline":
                await worker.handle_inline(
                    store, api, token, body, url, override=override, owner_ids=owners
                )
            else:
                await worker.handle_webhook(
                    store, api, token, body, url, override=override, owner_ids=owners
                )
        except Exception as exc:  # noqa: BLE001 - Rubika must always get its 200
            log.exception("webhook work failed")
            reply["error"] = _err(exc)
        return Response.json(reply)

    async def scheduled(self, controller: object, env: object, ctx: object) -> None:
        try:
            await worker.sweep_mutes(
                self._store(), self._api(), override=_var(self.env, "WEBHOOK_URL")
            )
        except Exception:  # noqa: BLE001 - a failed sweep must not crash the cron
            log.exception("mute sweep failed")

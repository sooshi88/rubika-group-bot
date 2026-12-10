"""FastAPI app: instant webhook ack, background processing, health, auto-register."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.client import RubikaAPI, RubikaError
from app.api.models import parse_inline, parse_update
from app.config import Config
from app.handlers.bot import Bot
from app.logging_setup import setup_logging
from app.storage.db import Database

log = logging.getLogger(__name__)

MUTE_SWEEP_SECONDS = 20
REGISTER_RETRY_SECONDS = 60


def warn_if_not_persistent(db_path: str) -> None:
    """Tell the operator when SQLite data will be lost on redeploy."""
    if db_path == ":memory:":
        log.warning("DB_PATH is :memory: - no data is saved.")
        return
    folder = os.path.dirname(os.path.abspath(db_path))
    if os.path.ismount(folder):
        log.info("persistent disk found at %s", folder)
        return
    log.warning(
        "No persistent disk at %s: group settings, admins and warnings reset when the "
        "service redeploys. Attach a disk with mount path /data and set DB_PATH=/data/bot.db.",
        folder,
    )


async def register_webhook(app: FastAPI, base_url: str) -> bool:
    api: RubikaAPI = app.state.api
    base = base_url.rstrip("/")
    try:
        await api.update_endpoint(f"{base}/webhook", "ReceiveUpdate")
        await api.update_endpoint(f"{base}/webhook/inline", "ReceiveInlineMessage")
    except RubikaError as exc:
        log.error("webhook registration failed: %s", exc)
        return False
    app.state.webhook_url = base
    log.info("webhook registered at %s", base)
    return True


async def _register_loop(app: FastAPI, config: Config) -> None:
    if not config.webhook_url:
        log.warning(
            "WEBHOOK_URL is not set; the bot will register the webhook from the first "
            "incoming request host. Set WEBHOOK_URL=https://your-domain to register now."
        )
        return
    while True:
        if await register_webhook(app, config.webhook_url):
            return
        await asyncio.sleep(REGISTER_RETRY_SECONDS)


async def _mute_loop(bot: Bot) -> None:
    while True:
        await asyncio.sleep(MUTE_SWEEP_SECONDS)
        try:
            for chat_id, user_id in await bot.db.expired_mutes(int(time.time())):
                await bot.db.unmute(chat_id, user_id)
                try:
                    await bot.api.unban_member(chat_id, user_id)
                except RubikaError as exc:
                    log.warning("auto-unmute failed: %s", exc)
        except Exception:  # noqa: BLE001
            log.exception("mute sweep failed")


def create_app(config: Config | None = None) -> FastAPI:
    cfg = config or Config.from_env()
    setup_logging(cfg.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db = Database(cfg.db_path)
        await db.connect()
        warn_if_not_persistent(cfg.db_path)
        api = RubikaAPI(cfg.bot_token, base=cfg.api_base, send_rate=cfg.send_rate)
        await api.start()
        bot = Bot(api, db, cfg)
        app.state.bot = bot
        app.state.api = api
        app.state.db = db
        app.state.webhook_url = None
        app.state.started_at = time.time()
        tasks = [
            asyncio.create_task(_register_loop(app, cfg)),
            asyncio.create_task(_mute_loop(bot)),
        ]
        log.info("bot started")
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            await api.close()
            await db.close()

    app = FastAPI(title="Rubika Group Manager", version="1.0.0", lifespan=lifespan)

    async def _ack(request: Request, handler: str) -> JSONResponse:
        try:
            body: Any = await request.json()
        except Exception:  # noqa: BLE001 - malformed body must not break the webhook
            log.warning("webhook body is not JSON")
            return JSONResponse({"status": "OK"})
        bot: Bot = request.app.state.bot
        if handler == "update":
            update = parse_update(body)
            if update is not None:
                asyncio.create_task(bot.handle_update(update))
        else:
            inline = parse_inline(body)
            if inline is not None:
                asyncio.create_task(bot.handle_inline(inline))
        _maybe_register_from_request(request, cfg)
        return JSONResponse({"status": "OK"})

    @app.post("/webhook")
    async def webhook(request: Request) -> JSONResponse:
        return await _ack(request, "update")

    @app.post("/webhook/inline")
    async def webhook_inline(request: Request) -> JSONResponse:
        return await _ack(request, "inline")

    @app.get("/health")
    async def health(request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "status": "ok",
                "uptime_seconds": int(time.time() - request.app.state.started_at),
                "webhook_url": request.app.state.webhook_url,
            }
        )

    @app.get("/")
    async def index() -> JSONResponse:
        return JSONResponse(
            {
                "name": "Rubika Group Manager",
                "webhook": "/webhook",
                "health": "/health",
            }
        )

    return app


def _maybe_register_from_request(request: Request, cfg: Config) -> None:
    """If WEBHOOK_URL is missing, learn the public URL from the request host."""
    if cfg.webhook_url:
        return
    host = request.headers.get("host")
    if not host:
        return
    proto = request.headers.get("x-forwarded-proto", "https")
    base = f"{proto}://{host}"
    if request.app.state.webhook_url == base:
        return
    request.app.state.webhook_url = base
    asyncio.create_task(register_webhook(request.app, base))

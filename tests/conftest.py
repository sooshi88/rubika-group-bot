"""Shared fixtures. No network: a fake API records every call."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api.client import RubikaError  # noqa: E402
from app.config import Config  # noqa: E402
from app.handlers.bot import Bot  # noqa: E402
from app.storage.db import Database  # noqa: E402

CHAT = "c0GROUP"
USER = "u0USER"
ADMIN = "u0ADMIN"
OTHER = "u0OTHER"


class FakeAPI:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.deleted: list[tuple[str, str]] = []
        self.banned: list[tuple[str, str]] = []
        self.unbanned: list[tuple[str, str]] = []
        self.edited: list[tuple[str, str, str]] = []
        self.keypads: list[dict[str, Any]] = []
        self.endpoints: list[tuple[str, str]] = []
        self.fail_send = False
        self._counter = 0

    async def send_message(
        self, chat_id, text, *, reply_to=None, inline_keypad=None, metadata=None
    ):
        if self.fail_send:
            raise RubikaError("sendMessage", "boom")
        self._counter += 1
        self.sent.append(
            {
                "chat_id": chat_id,
                "text": text,
                "reply_to": reply_to,
                "inline_keypad": inline_keypad,
                "metadata": metadata,
            }
        )
        return f"m{self._counter}"

    async def delete_message(self, chat_id, message_id):
        self.deleted.append((chat_id, message_id))

    async def ban_member(self, chat_id, user_id):
        self.banned.append((chat_id, user_id))

    async def unban_member(self, chat_id, user_id):
        self.unbanned.append((chat_id, user_id))

    async def edit_message_text(self, chat_id, message_id, text):
        self.edited.append((chat_id, message_id, text))

    async def edit_inline_keypad(self, chat_id, message_id, keypad):
        self.keypads.append(keypad)

    async def get_chat(self, chat_id):
        return {"chat": {"chat_id": chat_id, "chat_type": "Group"}}

    async def update_endpoint(self, url, endpoint_type):
        self.endpoints.append((url, endpoint_type))
        return {}

    async def get_me(self):
        return {"bot": {"bot_id": "b0BOT"}}

    def texts(self) -> list[str]:
        return [item["text"] for item in self.sent]


@pytest.fixture
async def db():
    database = Database(":memory:")
    await database.connect()
    yield database
    await database.close()


@pytest.fixture
def api():
    return FakeAPI()


@pytest.fixture
async def bot(db, api):
    config = Config(
        bot_token="test-token",
        webhook_url="https://example.test",
        db_path=":memory:",
        log_level="ERROR",
        send_rate=100.0,
        owner_ids=frozenset(),
    )
    instance = Bot(api, db, config)
    await db.add_admin(CHAT, ADMIN)
    yield instance


def make_update(
    *,
    text: str = "",
    message_id: str = "m1",
    sender_id: str = USER,
    chat_id: str = CHAT,
    reply_to: str | None = None,
    forwarded: bool = False,
    update_type: str = "NewMessage",
) -> dict[str, Any]:
    message: dict[str, Any] = {
        "message_id": message_id,
        "text": text,
        "time": "1700000000",
        "is_edited": False,
        "sender_type": "User",
        "sender_id": sender_id,
    }
    if reply_to:
        message["reply_to_message_id"] = reply_to
    if forwarded:
        message["forwarded_from"] = {
            "type_from": "Channel",
            "message_id": "x",
            "from_chat_id": "c0",
        }
    return {"update": {"type": update_type, "chat_id": chat_id, "new_message": message}}

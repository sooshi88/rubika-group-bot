"""Worker tests: a real SQLite file behind a fake D1, a fake fetch, no network.

Run from the repo root:
    .venv/bin/python -m pytest cloudflare/tests -q
"""

from __future__ import annotations

import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SRC = Path(__file__).resolve().parents[1] / "src"
for _path in (str(ROOT), str(SRC)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import worker  # noqa: E402
from rubika_api import WorkerRubikaAPI  # noqa: E402
from storage import STATEMENTS, D1Store  # noqa: E402

from app.api.errors import RubikaError  # noqa: E402

BASE = "https://botapi.rubika.ir/v3"
CHAT = "c0GROUP"
USER = "u0USER"


# -- fakes ---------------------------------------------------------------
class _Result:
    def __init__(self, changes: int, rows: list[dict[str, Any]]) -> None:
        self.meta = {"changes": changes}
        self.results = rows


class _Stmt:
    def __init__(self, fake: FakeD1, sql: str, args: tuple[Any, ...] = ()) -> None:
        self._fake = fake
        self._sql = sql
        self._args = args

    def bind(self, *args: Any) -> _Stmt:
        return _Stmt(self._fake, self._sql, args)

    async def run(self) -> _Result:
        cursor = self._fake.conn.execute(self._sql, self._args)
        self._fake.conn.commit()
        rows = [dict(row) for row in cursor.fetchall()] if cursor.description else []
        return _Result(cursor.rowcount, rows)

    async def first(self) -> dict[str, Any] | None:
        cursor = self._fake.conn.execute(self._sql, self._args)
        row = cursor.fetchone()
        return dict(row) if row is not None else None


class FakeD1:
    """Enough of the D1 binding for D1Store, on top of sqlite3."""

    def __init__(self) -> None:
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.batches = 0

    def prepare(self, sql: str) -> _Stmt:
        return _Stmt(self, sql)

    async def batch(self, statements: list[Any]) -> list[_Result]:
        self.batches += 1
        return [await statement.run() for statement in statements]


class FakeAPI:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.deleted: list[tuple[str, str]] = []
        self.unbanned: list[tuple[str, str]] = []
        self.banned: list[tuple[str, str]] = []
        self.endpoints: list[tuple[str, str]] = []

    async def send_message(
        self,
        chat_id: str,
        text: str,
        *,
        reply_to: str | None = None,
        inline_keypad: Any = None,
        metadata: Any = None,
    ) -> str:
        self.sent.append({"chat_id": chat_id, "text": text, "reply_to": reply_to})
        return f"m{len(self.sent)}"

    async def delete_message(self, chat_id: str, message_id: str) -> None:
        self.deleted.append((chat_id, message_id))

    async def ban_member(self, chat_id: str, user_id: str) -> None:
        self.banned.append((chat_id, user_id))

    async def unban_member(self, chat_id: str, user_id: str) -> None:
        self.unbanned.append((chat_id, user_id))

    async def edit_message_text(self, chat_id: str, message_id: str, text: str) -> None:
        return None

    async def edit_inline_keypad(self, chat_id: str, message_id: str, keypad: Any) -> None:
        return None

    async def get_chat(self, chat_id: str) -> dict[str, Any]:
        return {"chat": {"chat_id": chat_id, "chat_type": "Group"}}

    async def update_endpoint(self, url: str, endpoint_type: str) -> dict[str, Any]:
        self.endpoints.append((url, endpoint_type))
        return {}


def _update(text: str) -> dict[str, Any]:
    return {
        "update": {
            "type": "NewMessage",
            "chat_id": CHAT,
            "new_message": {
                "message_id": "m1",
                "text": text,
                "time": "1700000000",
                "sender_type": "User",
                "sender_id": USER,
            },
        }
    }


def _statements(text: str) -> list[str]:
    body = "\n".join(
        line for line in text.splitlines() if not line.strip().startswith("--")
    )
    return [" ".join(part.split()) for part in body.split(";") if part.strip()]


# -- tests ---------------------------------------------------------------
def test_schema_file_matches_worker() -> None:
    sql_file = Path(__file__).resolve().parents[1] / "schema.sql"
    assert _statements(sql_file.read_text(encoding="utf-8")) == [
        " ".join(statement.split()) for statement in STATEMENTS
    ]


def test_store_creates_tables_once() -> None:
    async def run() -> None:
        d1 = FakeD1()
        store = D1Store(d1)
        await store.ensure_schema()
        await store.ensure_schema()
        assert d1.batches == 1
        group = await store.get_group(CHAT)
        assert group.spam_max == 6 and group.anti_link is True

    import asyncio

    asyncio.run(run())


def test_send_message_posts_to_rubika() -> None:
    async def run() -> None:
        calls: list[tuple[str, dict[str, Any]]] = []

        async def transport(url: str, body: dict[str, Any]) -> tuple[int, str]:
            calls.append((url, body))
            return 200, '{"status":"OK","data":{"message_id":"m9"}}'

        api = WorkerRubikaAPI("TOKEN", transport=transport)
        assert await api.send_message("c1", "\u0633\u0644\u0627\u0645") == "m9"
        assert calls[0][0] == f"{BASE}/TOKEN/sendMessage"
        assert calls[0][1] == {"chat_id": "c1", "text": "\u0633\u0644\u0627\u0645"}

    import asyncio

    asyncio.run(run())


def test_error_status_raises() -> None:
    async def run() -> None:
        async def transport(url: str, body: dict[str, Any]) -> tuple[int, str]:
            return 200, '{"status":"ERROR","message":"bot is not admin"}'

        api = WorkerRubikaAPI("TOKEN", transport=transport)
        try:
            await api.delete_message("c1", "m1")
        except RubikaError as exc:
            assert exc.status == "ERROR"
            assert "not admin" in exc.message
        else:  # pragma: no cover - must not happen
            raise AssertionError("RubikaError was not raised")

    import asyncio

    asyncio.run(run())


def test_origin_from_request_and_override() -> None:
    assert worker.request_origin("https://bot.example.workers.dev/webhook") == (
        "https://bot.example.workers.dev"
    )
    assert worker.request_origin(
        "https://x.workers.dev/health", "https://bot.example.com/"
    ) == "https://bot.example.com"
    assert worker.request_origin("") is None


def test_webhook_registered_once_per_origin() -> None:
    async def run() -> None:
        worker._REGISTERED.clear()
        store = D1Store(FakeD1())
        await store.ensure_schema()
        api = FakeAPI()
        await worker.ensure_webhook(store, api, "https://bot.example.workers.dev")
        await worker.ensure_webhook(store, api, "https://bot.example.workers.dev")
        assert api.endpoints == [
            ("https://bot.example.workers.dev/webhook", "ReceiveUpdate"),
            ("https://bot.example.workers.dev/webhook/inline", "ReceiveInlineMessage"),
        ]
        assert await store.meta_get(worker.WEBHOOK_META_KEY) == (
            "https://bot.example.workers.dev/webhook"
        )
        worker._REGISTERED.clear()
        await worker.ensure_webhook(store, api, "https://bot.example.workers.dev")
        assert len(api.endpoints) == 2

    import asyncio

    asyncio.run(run())


def test_webhook_is_skipped_without_origin() -> None:
    async def run() -> None:
        worker._REGISTERED.clear()
        api = FakeAPI()
        assert await worker.ensure_webhook(D1Store(FakeD1()), api, None) is None
        assert api.endpoints == []

    import asyncio

    asyncio.run(run())


def test_link_message_is_deleted_and_warned() -> None:
    async def run() -> None:
        worker._REGISTERED.clear()
        store = D1Store(FakeD1())
        await store.ensure_schema()
        api = FakeAPI()
        await worker.handle_webhook(
            store,
            api,
            "TOKEN",
            _update("\u062e\u0631\u06cc\u062f \u0627\u0632 https://spam.example"),
            "https://bot.example.workers.dev/webhook",
        )
        assert (CHAT, "m1") in api.deleted
        texts = [item["text"] for item in api.sent]
        assert any("\u0627\u062e\u0637\u0627\u0631" in text for text in texts), texts

    import asyncio

    asyncio.run(run())


def test_flood_window_is_counted() -> None:
    async def run() -> None:
        store = D1Store(FakeD1())
        await store.ensure_schema()
        bot = worker.WorkerBot(FakeAPI(), store, worker.build_config("TOKEN", None))
        group = await store.get_group(CHAT)
        assert [bot.flooded(CHAT, USER, group) for _ in range(7)] == [
            False,
            False,
            False,
            False,
            False,
            False,
            True,
        ]
        await bot.save_flood(CHAT, USER)
        await bot.load_flood(CHAT, USER)
        assert len(bot._flood[(CHAT, USER)]) == 7

    import asyncio

    asyncio.run(run())


def test_cron_sweep_clears_expired_mutes() -> None:
    async def run() -> None:
        worker._REGISTERED.clear()
        store = D1Store(FakeD1())
        await store.ensure_schema()
        await store.mute(CHAT, USER, int(time.time()) - 10)
        api = FakeAPI()
        assert await worker.sweep_mutes(store, api) == 1
        assert api.unbanned == [(CHAT, USER)]

    import asyncio

    asyncio.run(run())

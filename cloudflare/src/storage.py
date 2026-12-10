"""D1 storage for the Cloudflare Worker.

Same data model and same method names as `app/storage/db.py`, so the existing
handlers in `app/handlers/` run unchanged on D1.

`Group` mirrors `app.storage.db.Group`; it is re-declared here because that
module imports aiosqlite, which the Worker does not have.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

STATEMENTS: tuple[str, ...] = (
    """CREATE TABLE IF NOT EXISTS groups (
    chat_id       TEXT PRIMARY KEY,
    title         TEXT NOT NULL DEFAULT '',
    anti_link     INTEGER NOT NULL DEFAULT 1,
    anti_forward  INTEGER NOT NULL DEFAULT 1,
    anti_spam     INTEGER NOT NULL DEFAULT 1,
    welcome       INTEGER NOT NULL DEFAULT 1,
    welcome_text  TEXT NOT NULL DEFAULT '',
    spam_max      INTEGER NOT NULL DEFAULT 6,
    spam_window   INTEGER NOT NULL DEFAULT 10,
    mute_minutes  INTEGER NOT NULL DEFAULT 10,
    warn_limit    INTEGER NOT NULL DEFAULT 3,
    warn_action   TEXT NOT NULL DEFAULT 'mute',
    locked        INTEGER NOT NULL DEFAULT 0
)""",
    """CREATE TABLE IF NOT EXISTS admins (
    chat_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    PRIMARY KEY (chat_id, user_id)
)""",
    """CREATE TABLE IF NOT EXISTS muted (
    chat_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    until   INTEGER NOT NULL,
    PRIMARY KEY (chat_id, user_id)
)""",
    """CREATE TABLE IF NOT EXISTS banned (
    chat_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    PRIMARY KEY (chat_id, user_id)
)""",
    """CREATE TABLE IF NOT EXISTS warnings (
    chat_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    count   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (chat_id, user_id)
)""",
    """CREATE TABLE IF NOT EXISTS seen (
    chat_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    PRIMARY KEY (chat_id, user_id)
)""",
    """CREATE TABLE IF NOT EXISTS flood (
    chat_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    ts      REAL NOT NULL
)""",
    "CREATE INDEX IF NOT EXISTS flood_key ON flood (chat_id, user_id)",
    """CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
)""",
)

BOOL_FIELDS = {"anti_link", "anti_forward", "anti_spam", "welcome", "locked"}
INT_FIELDS = {"spam_max", "spam_window", "mute_minutes", "warn_limit"}
TEXT_FIELDS = {"welcome_text", "warn_action", "title"}


@dataclass(slots=True)
class Group:
    chat_id: str
    title: str = ""
    anti_link: bool = True
    anti_forward: bool = True
    anti_spam: bool = True
    welcome: bool = True
    welcome_text: str = ""
    spam_max: int = 6
    spam_window: int = 10
    mute_minutes: int = 10
    warn_limit: int = 3
    warn_action: str = "mute"
    locked: bool = False


class D1PreparedStatement(Protocol):
    def bind(self, *values: Any) -> D1PreparedStatement: ...

    async def run(self) -> Any: ...

    async def first(self) -> Any: ...


class D1Database(Protocol):
    def prepare(self, sql: str) -> D1PreparedStatement: ...

    async def batch(self, statements: Sequence[Any]) -> Any: ...


def _get(row: Any, key: str) -> Any:
    """Read one column from a D1 row (dict-like or object-like)."""
    try:
        return row[key]
    except (KeyError, TypeError):
        return getattr(row, key, None)


def _rows(result: Any) -> list[Any]:
    rows = getattr(result, "results", None)
    return list(rows) if rows else []


def _changes(result: Any) -> int:
    meta = getattr(result, "meta", None)
    changes = _get(meta, "changes") if meta is not None else 0
    return int(changes or 0)


def _to_group(row: Any) -> Group:
    return Group(
        chat_id=str(_get(row, "chat_id")),
        title=str(_get(row, "title") or ""),
        anti_link=bool(_get(row, "anti_link")),
        anti_forward=bool(_get(row, "anti_forward")),
        anti_spam=bool(_get(row, "anti_spam")),
        welcome=bool(_get(row, "welcome")),
        welcome_text=str(_get(row, "welcome_text") or ""),
        spam_max=int(_get(row, "spam_max") or 1),
        spam_window=int(_get(row, "spam_window") or 1),
        mute_minutes=int(_get(row, "mute_minutes") or 1),
        warn_limit=int(_get(row, "warn_limit") or 1),
        warn_action=str(_get(row, "warn_action") or "mute"),
        locked=bool(_get(row, "locked")),
    )


class D1Store:
    """The subset of the `Database` interface the bot handlers use."""

    def __init__(self, db: D1Database) -> None:
        self._db = db
        self._ready = False

    # -- plumbing --------------------------------------------------------
    async def ensure_schema(self) -> None:
        """Create the tables once per Worker instance (idempotent)."""
        if self._ready:
            return
        await self._db.batch([self._db.prepare(sql) for sql in STATEMENTS])
        self._ready = True

    async def _run(self, sql: str, args: Sequence[Any] = ()) -> Any:
        return await self._db.prepare(sql).bind(*args).run()

    async def _first(self, sql: str, args: Sequence[Any] = ()) -> Any:
        return await self._db.prepare(sql).bind(*args).first()

    # -- groups ----------------------------------------------------------
    async def get_group(self, chat_id: str) -> Group:
        row = await self._first("SELECT * FROM groups WHERE chat_id = ?", (chat_id,))
        if row is None:
            await self._run("INSERT OR IGNORE INTO groups (chat_id) VALUES (?)", (chat_id,))
            row = await self._first("SELECT * FROM groups WHERE chat_id = ?", (chat_id,))
        if row is None:
            return Group(chat_id=chat_id)
        return _to_group(row)

    async def update_group(self, chat_id: str, **fields: object) -> None:
        await self.get_group(chat_id)
        sets: list[str] = []
        values: list[object] = []
        for key, value in fields.items():
            if key in BOOL_FIELDS:
                value = int(bool(value))
            elif key in INT_FIELDS:
                value = max(1, int(value))  # type: ignore[arg-type]
            elif key not in TEXT_FIELDS:
                continue
            sets.append(f"{key} = ?")
            values.append(value)
        if not sets:
            return
        values.append(chat_id)
        await self._run(f"UPDATE groups SET {', '.join(sets)} WHERE chat_id = ?", values)

    async def toggle(self, chat_id: str, field: str) -> bool:
        group = await self.get_group(chat_id)
        value = not bool(getattr(group, field))
        await self.update_group(chat_id, **{field: value})
        return value

    # -- admins ----------------------------------------------------------
    async def add_admin(self, chat_id: str, user_id: str) -> None:
        await self._run(
            "INSERT OR IGNORE INTO admins (chat_id, user_id) VALUES (?, ?)",
            (chat_id, user_id),
        )

    async def remove_admin(self, chat_id: str, user_id: str) -> None:
        await self._run(
            "DELETE FROM admins WHERE chat_id = ? AND user_id = ?", (chat_id, user_id)
        )

    async def is_admin(self, chat_id: str, user_id: str) -> bool:
        row = await self._first(
            "SELECT 1 AS found FROM admins WHERE chat_id = ? AND user_id = ?",
            (chat_id, user_id),
        )
        return row is not None

    async def list_admins(self, chat_id: str) -> list[str]:
        result = await self._run(
            "SELECT user_id FROM admins WHERE chat_id = ?", (chat_id,)
        )
        return [str(_get(row, "user_id")) for row in _rows(result)]

    # -- muted -----------------------------------------------------------
    async def mute(self, chat_id: str, user_id: str, until: int) -> None:
        await self._run(
            "INSERT INTO muted (chat_id, user_id, until) VALUES (?, ?, ?) "
            "ON CONFLICT(chat_id, user_id) DO UPDATE SET until = excluded.until",
            (chat_id, user_id, until),
        )

    async def unmute(self, chat_id: str, user_id: str) -> None:
        await self._run(
            "DELETE FROM muted WHERE chat_id = ? AND user_id = ?", (chat_id, user_id)
        )

    async def is_muted(self, chat_id: str, user_id: str) -> bool:
        row = await self._first(
            "SELECT until FROM muted WHERE chat_id = ? AND user_id = ?",
            (chat_id, user_id),
        )
        return row is not None and int(_get(row, "until") or 0) > int(time.time())

    async def expired_mutes(self, now: int, limit: int = 20) -> list[tuple[str, str]]:
        result = await self._run(
            "SELECT chat_id, user_id FROM muted WHERE until <= ? LIMIT ?", (now, limit)
        )
        return [
            (str(_get(row, "chat_id")), str(_get(row, "user_id"))) for row in _rows(result)
        ]

    # -- banned ----------------------------------------------------------
    async def ban(self, chat_id: str, user_id: str) -> None:
        await self._run(
            "INSERT OR IGNORE INTO banned (chat_id, user_id) VALUES (?, ?)",
            (chat_id, user_id),
        )

    async def unban(self, chat_id: str, user_id: str) -> None:
        await self._run(
            "DELETE FROM banned WHERE chat_id = ? AND user_id = ?", (chat_id, user_id)
        )

    async def is_banned(self, chat_id: str, user_id: str) -> bool:
        row = await self._first(
            "SELECT 1 AS found FROM banned WHERE chat_id = ? AND user_id = ?",
            (chat_id, user_id),
        )
        return row is not None

    # -- warnings --------------------------------------------------------
    async def add_warning(self, chat_id: str, user_id: str) -> int:
        await self._run(
            "INSERT INTO warnings (chat_id, user_id, count) VALUES (?, ?, 1) "
            "ON CONFLICT(chat_id, user_id) DO UPDATE SET count = count + 1",
            (chat_id, user_id),
        )
        row = await self._first(
            "SELECT count FROM warnings WHERE chat_id = ? AND user_id = ?",
            (chat_id, user_id),
        )
        return int(_get(row, "count") or 0) if row is not None else 0

    async def get_warnings(self, chat_id: str, user_id: str) -> int:
        row = await self._first(
            "SELECT count FROM warnings WHERE chat_id = ? AND user_id = ?",
            (chat_id, user_id),
        )
        return int(_get(row, "count") or 0) if row is not None else 0

    async def reset_warnings(self, chat_id: str, user_id: str) -> None:
        await self._run(
            "DELETE FROM warnings WHERE chat_id = ? AND user_id = ?", (chat_id, user_id)
        )

    # -- first-seen members ----------------------------------------------
    async def mark_seen(self, chat_id: str, user_id: str) -> bool:
        """True the first time this member is seen in this group."""
        result = await self._run(
            "INSERT OR IGNORE INTO seen (chat_id, user_id) VALUES (?, ?)",
            (chat_id, user_id),
        )
        return _changes(result) > 0

    # -- anti-spam window ------------------------------------------------
    async def flood_times(self, chat_id: str, user_id: str, since: float) -> list[float]:
        result = await self._run(
            "SELECT ts FROM flood WHERE chat_id = ? AND user_id = ? AND ts > ? "
            "ORDER BY ts",
            (chat_id, user_id, since),
        )
        return [float(_get(row, "ts") or 0.0) for row in _rows(result)]

    async def save_flood(self, chat_id: str, user_id: str, stamps: Sequence[float]) -> None:
        statements = [
            self._db.prepare("DELETE FROM flood WHERE chat_id = ? AND user_id = ?").bind(
                chat_id, user_id
            )
        ]
        for ts in stamps:
            statements.append(
                self._db.prepare(
                    "INSERT INTO flood (chat_id, user_id, ts) VALUES (?, ?, ?)"
                ).bind(chat_id, user_id, ts)
            )
        await self._db.batch(statements)

    # -- key/value -------------------------------------------------------
    async def meta_get(self, key: str) -> str | None:
        row = await self._first("SELECT value FROM meta WHERE key = ?", (key,))
        value = _get(row, "value") if row is not None else None
        return str(value) if value is not None else None

    async def meta_set(self, key: str, value: str) -> None:
        await self._run(
            "INSERT INTO meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

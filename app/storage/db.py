"""SQLite storage: per-group settings, admins, muted, banned, warnings."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS groups (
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
);
CREATE TABLE IF NOT EXISTS admins (
    chat_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    PRIMARY KEY (chat_id, user_id)
);
CREATE TABLE IF NOT EXISTS muted (
    chat_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    until   INTEGER NOT NULL,
    PRIMARY KEY (chat_id, user_id)
);
CREATE TABLE IF NOT EXISTS banned (
    chat_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    PRIMARY KEY (chat_id, user_id)
);
CREATE TABLE IF NOT EXISTS warnings (
    chat_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    count   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (chat_id, user_id)
);
CREATE TABLE IF NOT EXISTS seen (
    chat_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    PRIMARY KEY (chat_id, user_id)
);
"""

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


def _to_group(row: aiosqlite.Row) -> Group:
    return Group(
        chat_id=row["chat_id"],
        title=row["title"],
        anti_link=bool(row["anti_link"]),
        anti_forward=bool(row["anti_forward"]),
        anti_spam=bool(row["anti_spam"]),
        welcome=bool(row["welcome"]),
        welcome_text=row["welcome_text"],
        spam_max=row["spam_max"],
        spam_window=row["spam_window"],
        mute_minutes=row["mute_minutes"],
        warn_limit=row["warn_limit"],
        warn_action=row["warn_action"],
        locked=bool(row["locked"]),
    )


class Database:
    def __init__(self, path: str) -> None:
        self._path = path
        self._db: aiosqlite.Connection | None = None
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)

    async def connect(self) -> None:
        self._db = await aiosqlite.connect(self._path)
        self._db.row_factory = aiosqlite.Row
        await self._db.execute("PRAGMA journal_mode=WAL")
        await self._db.execute("PRAGMA synchronous=NORMAL")
        await self._db.executescript(SCHEMA)
        await self._db.commit()

    async def close(self) -> None:
        if self._db is not None:
            await self._db.close()
            self._db = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._db is None:
            raise RuntimeError("database is not connected")
        return self._db

    async def _fetchone(self, sql: str, args: tuple = ()) -> aiosqlite.Row | None:
        cursor = await self.conn.execute(sql, args)
        try:
            return await cursor.fetchone()
        finally:
            await cursor.close()

    async def _fetchall(self, sql: str, args: tuple = ()) -> list[aiosqlite.Row]:
        cursor = await self.conn.execute(sql, args)
        try:
            return list(await cursor.fetchall())
        finally:
            await cursor.close()

    # -- groups ----------------------------------------------------------
    async def get_group(self, chat_id: str) -> Group:
        row = await self._fetchone("SELECT * FROM groups WHERE chat_id = ?", (chat_id,))
        if row is None:
            await self.conn.execute("INSERT OR IGNORE INTO groups (chat_id) VALUES (?)", (chat_id,))
            await self.conn.commit()
            row = await self._fetchone("SELECT * FROM groups WHERE chat_id = ?", (chat_id,))
        assert row is not None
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
        await self.conn.execute(f"UPDATE groups SET {', '.join(sets)} WHERE chat_id = ?", values)
        await self.conn.commit()

    async def toggle(self, chat_id: str, field: str) -> bool:
        group = await self.get_group(chat_id)
        value = not bool(getattr(group, field))
        await self.update_group(chat_id, **{field: value})
        return value

    # -- admins ----------------------------------------------------------
    async def add_admin(self, chat_id: str, user_id: str) -> None:
        await self.conn.execute(
            "INSERT OR IGNORE INTO admins (chat_id, user_id) VALUES (?, ?)", (chat_id, user_id)
        )
        await self.conn.commit()

    async def remove_admin(self, chat_id: str, user_id: str) -> None:
        await self.conn.execute(
            "DELETE FROM admins WHERE chat_id = ? AND user_id = ?", (chat_id, user_id)
        )
        await self.conn.commit()

    async def is_admin(self, chat_id: str, user_id: str) -> bool:
        row = await self._fetchone(
            "SELECT 1 FROM admins WHERE chat_id = ? AND user_id = ?", (chat_id, user_id)
        )
        return row is not None

    async def list_admins(self, chat_id: str) -> list[str]:
        rows = await self._fetchall("SELECT user_id FROM admins WHERE chat_id = ?", (chat_id,))
        return [row["user_id"] for row in rows]

    # -- muted -----------------------------------------------------------
    async def mute(self, chat_id: str, user_id: str, until: int) -> None:
        await self.conn.execute(
            "INSERT INTO muted (chat_id, user_id, until) VALUES (?, ?, ?) "
            "ON CONFLICT(chat_id, user_id) DO UPDATE SET until = excluded.until",
            (chat_id, user_id, until),
        )
        await self.conn.commit()

    async def unmute(self, chat_id: str, user_id: str) -> None:
        await self.conn.execute(
            "DELETE FROM muted WHERE chat_id = ? AND user_id = ?", (chat_id, user_id)
        )
        await self.conn.commit()

    async def is_muted(self, chat_id: str, user_id: str) -> bool:
        row = await self._fetchone(
            "SELECT until FROM muted WHERE chat_id = ? AND user_id = ?", (chat_id, user_id)
        )
        return row is not None and int(row["until"]) > int(time.time())

    async def expired_mutes(self, now: int) -> list[tuple[str, str]]:
        rows = await self._fetchall(
            "SELECT chat_id, user_id FROM muted WHERE until <= ?", (now,)
        )
        return [(row["chat_id"], row["user_id"]) for row in rows]

    # -- banned ----------------------------------------------------------
    async def ban(self, chat_id: str, user_id: str) -> None:
        await self.conn.execute(
            "INSERT OR IGNORE INTO banned (chat_id, user_id) VALUES (?, ?)", (chat_id, user_id)
        )
        await self.conn.commit()

    async def unban(self, chat_id: str, user_id: str) -> None:
        await self.conn.execute(
            "DELETE FROM banned WHERE chat_id = ? AND user_id = ?", (chat_id, user_id)
        )
        await self.conn.commit()

    async def is_banned(self, chat_id: str, user_id: str) -> bool:
        row = await self._fetchone(
            "SELECT 1 FROM banned WHERE chat_id = ? AND user_id = ?", (chat_id, user_id)
        )
        return row is not None

    # -- warnings --------------------------------------------------------
    async def add_warning(self, chat_id: str, user_id: str) -> int:
        await self.conn.execute(
            "INSERT INTO warnings (chat_id, user_id, count) VALUES (?, ?, 1) "
            "ON CONFLICT(chat_id, user_id) DO UPDATE SET count = count + 1",
            (chat_id, user_id),
        )
        await self.conn.commit()
        row = await self._fetchone(
            "SELECT count FROM warnings WHERE chat_id = ? AND user_id = ?", (chat_id, user_id)
        )
        return int(row["count"]) if row else 0

    async def get_warnings(self, chat_id: str, user_id: str) -> int:
        row = await self._fetchone(
            "SELECT count FROM warnings WHERE chat_id = ? AND user_id = ?", (chat_id, user_id)
        )
        return int(row["count"]) if row else 0

    async def reset_warnings(self, chat_id: str, user_id: str) -> None:
        await self.conn.execute(
            "DELETE FROM warnings WHERE chat_id = ? AND user_id = ?", (chat_id, user_id)
        )
        await self.conn.commit()

    # -- first-seen members ----------------------------------------------
    async def mark_seen(self, chat_id: str, user_id: str) -> bool:
        """True the first time we see this member in this group."""
        cursor = await self.conn.execute(
            "INSERT OR IGNORE INTO seen (chat_id, user_id) VALUES (?, ?)", (chat_id, user_id)
        )
        await self.conn.commit()
        return cursor.rowcount > 0

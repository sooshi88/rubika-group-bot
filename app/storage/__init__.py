"""Storage layer.

The names below load on first use, so `app.storage` does not import aiosqlite
(the Cloudflare Worker uses D1 and has no aiosqlite).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.storage.db import Database, Group

__all__ = ["Database", "Group"]


def __getattr__(name: str) -> Any:
    if name in ("Database", "Group"):
        from app.storage import db

        return getattr(db, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

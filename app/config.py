"""Environment configuration. One required variable: BOT_TOKEN."""

from __future__ import annotations

import os
from dataclasses import dataclass

DEFAULT_API_BASE = "https://botapi.rubika.ir/v3"


def load_dotenv(path: str = ".env") -> None:
    """Read KEY=VALUE lines from .env. Real environment variables win."""
    try:
        with open(path, encoding="utf-8") as handle:
            lines = handle.readlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("\"'").strip()
        if key and value:
            os.environ.setdefault(key, value)


@dataclass(frozen=True, slots=True)
class Config:
    bot_token: str
    webhook_url: str | None
    db_path: str
    log_level: str
    send_rate: float
    owner_ids: frozenset[str]
    api_base: str = DEFAULT_API_BASE

    @classmethod
    def from_env(cls) -> Config:
        load_dotenv()
        token = os.getenv("BOT_TOKEN", "").strip()
        if not token:
            raise RuntimeError(
                "BOT_TOKEN is not set. Get a token from @BotFather in Rubika "
                "and put it in the .env file."
            )
        url = (os.getenv("WEBHOOK_URL") or os.getenv("PUBLIC_URL") or "").strip().rstrip("/")
        owners = frozenset(
            part.strip() for part in os.getenv("OWNER_ID", "").split(",") if part.strip()
        )
        return cls(
            bot_token=token,
            webhook_url=url or None,
            db_path=os.getenv("DB_PATH", "data/bot.db"),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
            send_rate=max(1.0, float(os.getenv("SEND_RATE", "20"))),
            owner_ids=owners,
            api_base=os.getenv("API_BASE", DEFAULT_API_BASE).rstrip("/"),
        )

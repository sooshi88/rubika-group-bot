"""`python -m app` starts the webhook server."""

from __future__ import annotations

import os

import uvicorn

from app.config import Config


def main() -> None:
    try:
        Config.from_env()
    except RuntimeError as exc:
        print(f"خطا: {exc}")
        raise SystemExit(1) from None
    uvicorn.run(
        "app.main:create_app",
        factory=True,
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8000")),
        log_config=None,
        access_log=False,
    )


if __name__ == "__main__":
    main()

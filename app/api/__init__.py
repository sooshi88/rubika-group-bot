"""API layer.

The names below load on first use, so `app.api.models` does not pull in httpx
(the Cloudflare Worker imports the models but has no httpx).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.api.client import RubikaAPI
    from app.api.errors import RubikaError

__all__ = ["RubikaAPI", "RubikaError"]


def __getattr__(name: str) -> Any:
    if name == "RubikaAPI":
        from app.api.client import RubikaAPI

        return RubikaAPI
    if name == "RubikaError":
        from app.api.errors import RubikaError

        return RubikaError
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

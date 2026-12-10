"""Errors shared by the API client and the Cloudflare Worker.

Kept in its own module so code can raise RubikaError without importing httpx.
"""

from __future__ import annotations


class RubikaError(Exception):
    """An API call failed. `method` and `status` help with logging."""

    def __init__(self, method: str, message: str, status: str | None = None) -> None:
        super().__init__(f"{method}: {message}")
        self.method = method
        self.message = message
        self.status = status

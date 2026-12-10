"""Safe parsing of webhook payloads. Never raises on bad input."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if value is None:
        return ""
    return str(value)


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


@dataclass(slots=True)
class Message:
    message_id: str
    text: str
    sender_id: str
    sender_type: str
    is_edited: bool
    reply_to_message_id: str | None
    forwarded: bool
    has_file: bool
    time: int


@dataclass(slots=True)
class Update:
    type: str
    chat_id: str
    message: Message | None = None
    removed_message_id: str | None = None
    event_type: str | None = None


@dataclass(slots=True)
class InlineMessage:
    chat_id: str
    message_id: str
    sender_id: str
    button_id: str
    text: str


def parse_message(raw: Any) -> Message | None:
    data = _dict(raw)
    message_id = _text(data.get("message_id"))
    if not message_id:
        return None
    reply_to = _text(data.get("reply_to_message_id")) or None
    try:
        sent_at = int(data.get("time") or 0)
    except (TypeError, ValueError):
        sent_at = 0
    return Message(
        message_id=message_id,
        text=_text(data.get("text")),
        sender_id=_text(data.get("sender_id")),
        sender_type=_text(data.get("sender_type")) or "User",
        is_edited=bool(data.get("is_edited")),
        reply_to_message_id=reply_to,
        forwarded=bool(_dict(data.get("forwarded_from"))),
        has_file=bool(_dict(data.get("file"))),
        time=sent_at,
    )


def parse_update(body: Any) -> Update | None:
    """Parse a ReceiveUpdate body. Returns None for anything unusable."""
    if not isinstance(body, dict):
        return None
    raw = body.get("update", body)
    if not isinstance(raw, dict):
        return None
    chat_id = _text(raw.get("chat_id"))
    if not chat_id:
        return None
    update_type = _text(raw.get("type"))
    if not update_type:
        return None
    event = _dict(raw.get("event_data"))
    return Update(
        type=update_type,
        chat_id=chat_id,
        message=parse_message(raw.get("new_message") or raw.get("updated_message")),
        removed_message_id=_text(raw.get("removed_message_id")) or None,
        event_type=_text(event.get("type")) or None,
    )


def parse_inline(body: Any) -> InlineMessage | None:
    """Parse a ReceiveInlineMessage body. Returns None for anything unusable."""
    if not isinstance(body, dict):
        return None
    raw = body.get("inline_message", body)
    if not isinstance(raw, dict):
        return None
    chat_id = _text(raw.get("chat_id"))
    message_id = _text(raw.get("message_id"))
    if not chat_id or not message_id:
        return None
    aux = _dict(raw.get("aux_data"))
    return InlineMessage(
        chat_id=chat_id,
        message_id=message_id,
        sender_id=_text(raw.get("sender_id")),
        button_id=_text(aux.get("button_id")),
        text=_text(raw.get("text")),
    )

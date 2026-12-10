"""Parsing tests: bad input must return None, never raise."""

from __future__ import annotations

import pytest

from app.api.models import parse_inline, parse_update
from tests.conftest import CHAT, USER, make_update


def test_parse_new_message():
    update = parse_update(make_update(text="hello"))
    assert update is not None
    assert update.type == "NewMessage"
    assert update.chat_id == CHAT
    assert update.message is not None
    assert update.message.text == "hello"
    assert update.message.sender_id == USER


def test_parse_forwarded():
    update = parse_update(make_update(text="x", forwarded=True))
    assert update is not None and update.message is not None
    assert update.message.forwarded is True


@pytest.mark.parametrize(
    "body",
    [
        None,
        [],
        "text",
        42,
        {},
        {"update": None},
        {"update": {}},
        {"update": {"type": "NewMessage"}},
    ],
)
def test_parse_bad_update_returns_none(body):
    assert parse_update(body) is None


def test_parse_update_with_missing_message_fields():
    update = parse_update({"update": {"type": "RemovedMessage", "chat_id": CHAT}})
    assert update is not None
    assert update.message is None


def test_parse_inline_click():
    inline = parse_inline(
        {
            "inline_message": {
                "sender_id": USER,
                "chat_id": CHAT,
                "message_id": "m9",
                "aux_data": {"button_id": "t:anti_link"},
            }
        }
    )
    assert inline is not None
    assert inline.button_id == "t:anti_link"


@pytest.mark.parametrize("body", [None, {}, {"inline_message": {}}, "x"])
def test_parse_bad_inline_returns_none(body):
    assert parse_inline(body) is None

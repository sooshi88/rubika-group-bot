"""Welcome, panel buttons, storage and HTTP endpoint tests."""

from __future__ import annotations

from app.api.models import parse_inline, parse_update
from tests.conftest import ADMIN, CHAT, OTHER, USER, make_update


async def test_welcome_sent_once_per_member(bot, api):
    api.sent.clear()
    await bot.handle_update(parse_update(make_update(text="سلام", sender_id=OTHER)))
    assert len(api.sent) == 1
    assert "خوش آمدی" in api.sent[0]["text"]
    await bot.handle_update(
        parse_update(make_update(text="سلام دوباره", sender_id=OTHER, message_id="m2"))
    )
    assert len(api.sent) == 1


async def test_welcome_mentions_member(bot, api):
    api.sent.clear()
    await bot.handle_update(parse_update(make_update(text="سلام", sender_id=OTHER)))
    parts = api.sent[0]["metadata"]["meta_data_parts"]
    assert parts[0]["type"] == "MentionText"
    assert parts[0]["mention_text_user_id"] == OTHER
    assert parts[0]["from_index"] == 5
    assert parts[0]["length"] == len("عضو جدید".encode("utf-16-le")) // 2


async def test_custom_welcome_text(bot, api, db):
    await db.update_group(CHAT, welcome_text="درود {name}")
    api.sent.clear()
    await bot.handle_update(parse_update(make_update(text="سلام", sender_id=OTHER)))
    assert api.sent[0]["text"] == "درود عضو جدید"


async def test_welcome_can_be_disabled(bot, api, db):
    await db.update_group(CHAT, welcome=False)
    api.sent.clear()
    await bot.handle_update(parse_update(make_update(text="سلام", sender_id=OTHER)))
    assert api.sent == []


async def test_panel_button_toggles_setting(bot, api, db):
    before = (await db.get_group(CHAT)).anti_link
    inline = parse_inline(
        {
            "inline_message": {
                "sender_id": ADMIN,
                "chat_id": CHAT,
                "message_id": "m1",
                "aux_data": {"button_id": "t:anti_link"},
            }
        }
    )
    await bot.handle_inline(inline)
    assert (await db.get_group(CHAT)).anti_link is not before
    assert api.edited and "تنظیمات" in api.edited[0][2]


async def test_panel_button_needs_admin(bot, api, db):
    before = (await db.get_group(CHAT)).anti_link
    inline = parse_inline(
        {
            "inline_message": {
                "sender_id": USER,
                "chat_id": CHAT,
                "message_id": "m1",
                "aux_data": {"button_id": "t:anti_link"},
            }
        }
    )
    await bot.handle_inline(inline)
    assert (await db.get_group(CHAT)).anti_link is before


async def test_panel_edit_failure_falls_back_to_new_message(bot, api, db):
    from app.api.client import RubikaError

    async def boom(*args, **kwargs):
        raise RubikaError("editMessageText", "old message")

    api.edit_message_text = boom
    inline = parse_inline(
        {
            "inline_message": {
                "sender_id": ADMIN,
                "chat_id": CHAT,
                "message_id": "m1",
                "aux_data": {"button_id": "t:welcome"},
            }
        }
    )
    await bot.handle_inline(inline)
    assert api.sent and api.sent[-1]["inline_keypad"] is not None


async def test_settings_persist_across_reconnect(tmp_path):
    from app.storage.db import Database

    path = str(tmp_path / "bot.db")
    first = Database(path)
    await first.connect()
    await first.update_group(CHAT, anti_link=False, warn_limit=7)
    await first.add_admin(CHAT, ADMIN)
    await first.close()

    second = Database(path)
    await second.connect()
    group = await second.get_group(CHAT)
    assert group.anti_link is False
    assert group.warn_limit == 7
    assert await second.is_admin(CHAT, ADMIN) is True
    await second.close()


async def test_is_group_heuristic(bot):
    assert await bot.is_group(CHAT, USER) is True
    assert await bot.is_group(USER, USER) is False


async def test_health_and_webhook_endpoint():
    from fastapi.testclient import TestClient

    from app.config import Config
    from app.main import create_app

    config = Config(
        bot_token="test-token",
        webhook_url=None,
        db_path=":memory:",
        log_level="ERROR",
        send_rate=100.0,
        owner_ids=frozenset(),
    )
    app = create_app(config)
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        ok = client.post("/webhook", json=make_update(text="/help"))
        assert ok.status_code == 200
        assert ok.json()["status"] == "OK"

        bad = client.post("/webhook", content=b"not json")
        assert bad.status_code == 200

        inline = client.post("/webhook/inline", json={"inline_message": {}})
        assert inline.status_code == 200

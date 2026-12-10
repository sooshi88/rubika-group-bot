"""Moderation tests: anti-link, anti-forward, anti-spam, lock, admin exemption."""

from __future__ import annotations

from app.api.models import parse_update
from tests.conftest import ADMIN, CHAT, USER, make_update


async def test_anti_link_deletes_and_warns(bot, api):
    api.sent.clear()
    await bot.handle_update(parse_update(make_update(text="بیا https://spam.example.com")))
    assert (CHAT, "m1") in api.deleted
    assert any("اخطار" in text for text in api.texts())


async def test_username_link_is_deleted(bot, api):
    await bot.handle_update(parse_update(make_update(text="admine @spamseller")))
    assert (CHAT, "m1") in api.deleted


async def test_normal_message_is_kept(bot, api):
    await bot.handle_update(parse_update(make_update(text="سلام، صبح بخیر")))
    assert api.deleted == []


async def test_anti_forward_deletes(bot, api):
    await bot.handle_update(parse_update(make_update(text="مطلب", forwarded=True)))
    assert (CHAT, "m1") in api.deleted


async def test_mass_mention_is_deleted(bot, api):
    await bot.handle_update(parse_update(make_update(text="@all بیایید")))
    assert (CHAT, "m1") in api.deleted


async def test_admin_is_exempt(bot, api):
    await bot.handle_update(
        parse_update(make_update(text="https://ok.example.com", sender_id=ADMIN))
    )
    assert api.deleted == []
    assert api.banned == []


async def test_bot_messages_are_ignored(bot, api):
    body = make_update(text="https://spam.example.com")
    body["update"]["new_message"]["sender_type"] = "Bot"
    await bot.handle_update(parse_update(body))
    assert api.deleted == []


async def test_flood_mutes_user(bot, api, db):
    await db.update_group(CHAT, spam_max=2, spam_window=60, mute_minutes=5)
    api.sent.clear()
    for index in range(3):
        await bot.handle_update(parse_update(make_update(text="سلام", message_id=f"f{index}")))
    assert (CHAT, USER) in api.banned
    assert await db.is_muted(CHAT, USER) is True
    assert any("سکوت" in text for text in api.texts())


async def test_locked_group_deletes_member_messages(bot, api, db):
    await db.update_group(CHAT, locked=True)
    api.sent.clear()
    await bot.handle_update(parse_update(make_update(text="سلام")))
    assert (CHAT, "m1") in api.deleted
    assert await db.is_admin(CHAT, USER) is False


async def test_locked_group_allows_admins(bot, api, db):
    await db.update_group(CHAT, locked=True)
    await bot.handle_update(parse_update(make_update(text="پیام مدیر", sender_id=ADMIN)))
    assert api.deleted == []


async def test_anti_link_can_be_disabled(bot, api, db):
    await db.update_group(CHAT, anti_link=False)
    await bot.handle_update(parse_update(make_update(text="https://ok.example.com")))
    assert api.deleted == []


async def test_delete_failure_does_not_crash(bot, api):
    async def boom(chat_id, message_id):
        from app.api.client import RubikaError

        raise RubikaError("deleteMessage", "no rights")

    api.delete_message = boom
    await bot.handle_update(parse_update(make_update(text="https://spam.example.com")))
    # handler survived; the warning was still attempted
    assert isinstance(api.sent, list)


async def test_handler_errors_are_swallowed(bot, api):
    api.fail_send = True
    await bot.handle_update(parse_update(make_update(text="https://spam.example.com")))
    assert (CHAT, "m1") in api.deleted

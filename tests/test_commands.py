"""Command tests: admin commands, aliases, permissions, warnings, panel."""

from __future__ import annotations

from app.api.models import parse_update
from tests.conftest import ADMIN, CHAT, OTHER, USER, make_update


async def test_help_works_for_everyone(bot, api):
    api.sent.clear()
    await bot.handle_update(parse_update(make_update(text="/help")))
    assert any("راهنما" in text for text in api.texts())


async def test_persian_help_alias(bot, api):
    api.sent.clear()
    await bot.handle_update(parse_update(make_update(text="/راهنما")))
    assert any("راهنما" in text for text in api.texts())


async def test_normal_user_cannot_ban(bot, api):
    api.sent.clear()
    await bot.handle_update(parse_update(make_update(text="/ban u0TARGET")))
    assert api.banned == []
    assert any("مدیران" in text for text in api.texts())


async def test_admin_bans_by_id(bot, api):
    await bot.handle_update(parse_update(make_update(text="/ban u0TARGET", sender_id=ADMIN)))
    assert (CHAT, "u0TARGET") in api.banned


async def test_admin_bans_by_reply(bot, api):
    await bot.handle_update(
        parse_update(make_update(text="سلام", message_id="m50", sender_id=OTHER))
    )
    await bot.handle_update(
        parse_update(make_update(text="/ban", message_id="m51", sender_id=ADMIN, reply_to="m50"))
    )
    assert (CHAT, OTHER) in api.banned


async def test_ban_requires_target(bot, api):
    api.sent.clear()
    await bot.handle_update(parse_update(make_update(text="/ban", sender_id=ADMIN)))
    assert api.banned == []
    assert any("مشخص" in text for text in api.texts())


async def test_admin_cannot_ban_admin(bot, api):
    await bot.handle_update(parse_update(make_update(text="/ban u0ADMIN", sender_id=ADMIN)))
    assert api.banned == []


async def test_unban(bot, api):
    await bot.handle_update(parse_update(make_update(text="/unban u0TARGET", sender_id=ADMIN)))
    assert (CHAT, "u0TARGET") in api.unbanned


async def test_mute_and_unmute(bot, api, db):
    await bot.handle_update(parse_update(make_update(text="/mute u0TARGET 7", sender_id=ADMIN)))
    assert (CHAT, "u0TARGET") in api.banned
    assert await db.is_muted(CHAT, "u0TARGET") is True
    await bot.handle_update(parse_update(make_update(text="/unmute u0TARGET", sender_id=ADMIN)))
    assert (CHAT, "u0TARGET") in api.unbanned
    assert await db.is_muted(CHAT, "u0TARGET") is False


async def test_warn_reaches_limit_and_mutes(bot, api, db):
    await db.update_group(CHAT, warn_limit=2, warn_action="mute", mute_minutes=3)
    await bot.handle_update(parse_update(make_update(text="/warn u0TARGET", sender_id=ADMIN)))
    assert await db.get_warnings(CHAT, "u0TARGET") == 1
    await bot.handle_update(parse_update(make_update(text="/warn u0TARGET", sender_id=ADMIN)))
    assert (CHAT, "u0TARGET") in api.banned
    assert await db.get_warnings(CHAT, "u0TARGET") == 0


async def test_warn_limit_can_ban(bot, api, db):
    await db.update_group(CHAT, warn_limit=1, warn_action="ban")
    await bot.handle_update(parse_update(make_update(text="/warn u0TARGET", sender_id=ADMIN)))
    assert (CHAT, "u0TARGET") in api.banned
    assert await db.is_banned(CHAT, "u0TARGET") is True


async def test_unwarn_clears_warnings(bot, api, db):
    await db.update_group(CHAT, warn_limit=5)
    await bot.handle_update(parse_update(make_update(text="/warn u0TARGET", sender_id=ADMIN)))
    await bot.handle_update(parse_update(make_update(text="/unwarn u0TARGET", sender_id=ADMIN)))
    assert await db.get_warnings(CHAT, "u0TARGET") == 0


async def test_del_removes_replied_message(bot, api):
    await bot.handle_update(
        parse_update(make_update(text="/del", message_id="m60", sender_id=ADMIN, reply_to="m59"))
    )
    assert (CHAT, "m59") in api.deleted
    assert (CHAT, "m60") in api.deleted


async def test_del_without_reply_asks_for_reply(bot, api):
    api.sent.clear()
    await bot.handle_update(parse_update(make_update(text="/del", sender_id=ADMIN)))
    assert api.deleted == []
    assert any("ریپلای" in text for text in api.texts())


async def test_setwelcome_saves_text(bot, api, db):
    await bot.handle_update(
        parse_update(make_update(text="/setwelcome سلام {name} خوش آمدی", sender_id=ADMIN))
    )
    group = await db.get_group(CHAT)
    assert group.welcome_text == "سلام {name} خوش آمدی"


async def test_setwelcome_shows_current(bot, api):
    api.sent.clear()
    await bot.handle_update(parse_update(make_update(text="/setwelcome", sender_id=ADMIN)))
    assert any("خوش‌آمد" in text for text in api.texts())


async def test_lock_and_unlock(bot, api, db):
    await bot.handle_update(parse_update(make_update(text="/lock", sender_id=ADMIN)))
    assert (await db.get_group(CHAT)).locked is True
    await bot.handle_update(parse_update(make_update(text="/unlock", sender_id=ADMIN)))
    assert (await db.get_group(CHAT)).locked is False


async def test_settings_lists_state(bot, api):
    api.sent.clear()
    await bot.handle_update(parse_update(make_update(text="/settings", sender_id=ADMIN)))
    assert any("تنظیمات" in text for text in api.texts())


async def test_panel_sends_buttons(bot, api):
    api.sent.clear()
    await bot.handle_update(parse_update(make_update(text="/panel", sender_id=ADMIN)))
    payload = api.sent[-1]
    assert payload["inline_keypad"] is not None
    assert len(payload["inline_keypad"]["rows"]) >= 3


async def test_first_panel_user_becomes_admin(bot, api, db):
    await db.remove_admin(CHAT, ADMIN)
    await bot.handle_update(parse_update(make_update(text="/panel", sender_id=USER)))
    assert await db.is_admin(CHAT, USER) is True
    assert api.sent[-1]["inline_keypad"] is not None


async def test_bootstrap_admin_does_not_overwrite(bot, api, db):
    await bot.handle_update(parse_update(make_update(text="/panel", sender_id=USER)))
    assert await db.is_admin(CHAT, ADMIN) is True
    assert await db.is_admin(CHAT, USER) is False


async def test_unknown_command_is_ignored(bot, api, db):
    await db.mark_seen(CHAT, ADMIN)
    api.sent.clear()
    await bot.handle_update(parse_update(make_update(text="/nonsense", sender_id=ADMIN)))
    assert api.sent == []

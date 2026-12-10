"""Group moderation checks. Returns True when the message was handled."""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.filters.text import has_link, has_mass_mention

if TYPE_CHECKING:
    from app.api.models import Message
    from app.handlers.bot import Bot
    from app.storage.db import Group


async def check(bot: Bot, chat_id: str, msg: Message, group: Group) -> bool:
    if group.locked:
        await bot.delete(chat_id, msg.message_id)
        await bot.notice(chat_id, "🔒 گروه قفل است. فقط مدیران می‌توانند پیام بفرستند.")
        return True

    if group.anti_link and has_link(msg.text):
        await bot.delete(chat_id, msg.message_id)
        await bot.warn(chat_id, msg.sender_id, "ارسال لینک یا یوزرنیم تبلیغاتی مجاز نیست.")
        return True

    if group.anti_forward and (msg.forwarded or has_mass_mention(msg.text)):
        await bot.delete(chat_id, msg.message_id)
        await bot.warn(chat_id, msg.sender_id, "فوروارد و منشن گروهی مجاز نیست.")
        return True

    if group.anti_spam and bot.flooded(chat_id, msg.sender_id, group):
        await bot.delete(chat_id, msg.message_id)
        await bot.mute(chat_id, msg.sender_id, group.mute_minutes, reason="ارسال پیام زیاد (اسپم)")
        return True

    return False

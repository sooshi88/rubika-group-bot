"""Inline keypad settings panel."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from app.api.client import RubikaError
from app.storage.db import Group

if TYPE_CHECKING:
    from app.api.models import InlineMessage
    from app.handlers.bot import Bot

FIELDS = {"anti_link", "anti_forward", "anti_spam", "welcome", "locked"}
LABELS = {
    "anti_link": "ضد لینک",
    "anti_forward": "ضد فوروارد",
    "anti_spam": "ضد اسپم",
    "welcome": "خوش‌آمد",
    "locked": "قفل گروه",
}


def _mark(value: bool) -> str:
    return "✅" if value else "❌"


def _button(button_id: str, text: str) -> dict[str, str]:
    return {"id": button_id, "type": "Simple", "button_text": text}


def panel_text(group: Group) -> str:
    return (
        "⚙️ تنظیمات گروه\n\n"
        f"{_mark(group.anti_link)} ضد لینک و یوزرنیم تبلیغاتی\n"
        f"{_mark(group.anti_forward)} ضد فوروارد و منشن گروهی\n"
        f"{_mark(group.anti_spam)} ضد اسپم ({group.spam_max} پیام در {group.spam_window} ثانیه)\n"
        f"{_mark(group.welcome)} پیام خوش‌آمد\n"
        f"{_mark(group.locked)} قفل گروه\n\n"
        f"اخطارها: {group.warn_limit} اخطار، سپس "
        f"{'مسدودی' if group.warn_action == 'ban' else 'سکوت موقت'}\n"
        "برای روشن/خاموش کردن، روی دکمه بزنید."
    )


def panel_keypad(group: Group) -> dict[str, Any]:
    return {
        "rows": [
            {
                "buttons": [
                    _button("t:anti_link", f"{_mark(group.anti_link)} {LABELS['anti_link']}"),
                    _button(
                        "t:anti_forward",
                        f"{_mark(group.anti_forward)} {LABELS['anti_forward']}",
                    ),
                ]
            },
            {
                "buttons": [
                    _button("t:anti_spam", f"{_mark(group.anti_spam)} {LABELS['anti_spam']}"),
                    _button("t:welcome", f"{_mark(group.welcome)} {LABELS['welcome']}"),
                ]
            },
            {"buttons": [_button("t:locked", f"{_mark(group.locked)} {LABELS['locked']}")]},
        ],
        "resize_keyboard": True,
    }


async def on_button(bot: Bot, inline: InlineMessage) -> None:
    button_id = inline.button_id
    if not button_id:
        return
    if not await bot.is_admin(inline.chat_id, inline.sender_id):
        await bot.send(inline.chat_id, "⛔ فقط مدیران می‌توانند تنظیمات را تغییر دهند.")
        return
    if button_id.startswith("t:") and button_id[2:] in FIELDS:
        field = button_id[2:]
        value = await bot.db.toggle(inline.chat_id, field)
        state = "روشن" if value else "خاموش"
        await bot.send(inline.chat_id, f"«{LABELS[field]}» {state} شد.")

    group = await bot.db.get_group(inline.chat_id)
    text = panel_text(group)
    keypad = panel_keypad(group)
    try:
        await bot.api.edit_message_text(inline.chat_id, inline.message_id, text)
        await bot.api.edit_inline_keypad(inline.chat_id, inline.message_id, keypad)
    except RubikaError:
        await bot.send(inline.chat_id, text, inline_keypad=keypad)

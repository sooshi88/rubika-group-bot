"""Inline keypad settings panel."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from app.api.errors import RubikaError

if TYPE_CHECKING:
    from app.api.models import InlineMessage
    from app.handlers.bot import Bot
    from app.storage.db import Group

FIELDS = {"anti_link", "anti_forward", "anti_spam", "welcome", "locked"}
LABELS = {
    "anti_link": "\u0636\u062f \u0644\u06cc\u0646\u06a9",
    "anti_forward": "\u0636\u062f \u0641\u0648\u0631\u0648\u0627\u0631\u062f",
    "anti_spam": "\u0636\u062f \u0627\u0633\u067e\u0627\u0645",
    "welcome": "\u062e\u0648\u0634\u200c\u0622\u0645\u062f",
    "locked": "\u0642\u0641\u0644 \u06af\u0631\u0648\u0647",
}


def _mark(value: bool) -> str:
    return "\u2705" if value else "\u274c"


def _button(button_id: str, text: str) -> dict[str, str]:
    return {"id": button_id, "type": "Simple", "button_text": text}


def panel_text(group: Group) -> str:
    return (
        "\u2699\ufe0f \u062a\u0646\u0638\u06cc\u0645\u0627\u062a \u06af\u0631\u0648\u0647\n\n"
        f"{_mark(group.anti_link)} \u0636\u062f \u0644\u06cc\u0646\u06a9 \u0648 \u06cc\u0648\u0632\u0631\u0646\u06cc\u0645 \u062a\u0628\u0644\u06cc\u063a\u0627\u062a\u06cc\n"
        f"{_mark(group.anti_forward)} \u0636\u062f \u0641\u0648\u0631\u0648\u0627\u0631\u062f \u0648 \u0645\u0646\u0634\u0646 \u06af\u0631\u0648\u0647\u06cc\n"
        f"{_mark(group.anti_spam)} \u0636\u062f \u0627\u0633\u067e\u0627\u0645 ({group.spam_max} \u067e\u06cc\u0627\u0645 \u062f\u0631 {group.spam_window} \u062b\u0627\u0646\u06cc\u0647)\n"
        f"{_mark(group.welcome)} \u067e\u06cc\u0627\u0645 \u062e\u0648\u0634\u200c\u0622\u0645\u062f\n"
        f"{_mark(group.locked)} \u0642\u0641\u0644 \u06af\u0631\u0648\u0647\n\n"
        f"\u0627\u062e\u0637\u0627\u0631\u0647\u0627: {group.warn_limit} \u0627\u062e\u0637\u0627\u0631\u060c \u0633\u067e\u0633 "
        f"{'\u0645\u0633\u062f\u0648\u062f\u06cc' if group.warn_action == 'ban' else '\u0633\u06a9\u0648\u062a \u0645\u0648\u0642\u062a'}\n"
        "\u0628\u0631\u0627\u06cc \u0631\u0648\u0634\u0646/\u062e\u0627\u0645\u0648\u0634 \u06a9\u0631\u062f\u0646\u060c \u0631\u0648\u06cc \u062f\u06a9\u0645\u0647 \u0628\u0632\u0646\u06cc\u062f."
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
        await bot.send(inline.chat_id, "\u26d4 \u0641\u0642\u0637 \u0645\u062f\u06cc\u0631\u0627\u0646 \u0645\u06cc\u200c\u062a\u0648\u0627\u0646\u0646\u062f \u062a\u0646\u0638\u06cc\u0645\u0627\u062a \u0631\u0627 \u062a\u063a\u06cc\u06cc\u0631 \u062f\u0647\u0646\u062f.")
        return
    if button_id.startswith("t:") and button_id[2:] in FIELDS:
        field = button_id[2:]
        value = await bot.db.toggle(inline.chat_id, field)
        state = "\u0631\u0648\u0634\u0646" if value else "\u062e\u0627\u0645\u0648\u0634"
        await bot.send(inline.chat_id, f"\u00ab{LABELS[field]}\u00bb {state} \u0634\u062f.")

    group = await bot.db.get_group(inline.chat_id)
    text = panel_text(group)
    keypad = panel_keypad(group)
    try:
        await bot.api.edit_message_text(inline.chat_id, inline.message_id, text)
        await bot.api.edit_inline_keypad(inline.chat_id, inline.message_id, keypad)
    except RubikaError:
        await bot.send(inline.chat_id, text, inline_keypad=keypad)

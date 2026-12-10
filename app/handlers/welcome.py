"""Welcome message for new group members.

The official API sends no "member joined" update for users, so the bot greets a
member the first time it sees them in the group.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.api.models import Message
    from app.handlers.bot import Bot

DEFAULT_WELCOME = "سلام {name} عزیز! به گروه خوش آمدی 🌹"
PLACEHOLDER = "عضو جدید"


def _u16_length(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


async def maybe_welcome(bot: Bot, chat_id: str, msg: Message) -> None:
    group = await bot.db.get_group(chat_id)
    if not group.welcome:
        return
    if not await bot.db.mark_seen(chat_id, msg.sender_id):
        return

    template = group.welcome_text or DEFAULT_WELCOME
    text = template.replace("{name}", PLACEHOLDER)
    metadata = None
    index = text.find(PLACEHOLDER)
    if "{name}" in template and index >= 0:
        metadata = {
            "meta_data_parts": [
                {
                    "type": "MentionText",
                    "from_index": _u16_length(text[:index]),
                    "length": _u16_length(PLACEHOLDER),
                    "mention_text_user_id": msg.sender_id,
                }
            ]
        }
    await bot.send(chat_id, text, metadata=metadata)

"""Admin commands, with Persian and English aliases."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

from app.handlers import panel
from app.handlers.texts import HELP_TEXT

if TYPE_CHECKING:
    from app.api.models import Message
    from app.handlers.bot import Bot

ALIASES: dict[str, str] = {
    "ban": "ban",
    "بن": "ban",
    "مسدود": "ban",
    "unban": "unban",
    "آنبن": "unban",
    "رفعمسدودی": "unban",
    "mute": "mute",
    "سکوت": "mute",
    "unmute": "unmute",
    "آزاد": "unmute",
    "رفعسکوت": "unmute",
    "warn": "warn",
    "اخطار": "warn",
    "هشدار": "warn",
    "unwarn": "unwarn",
    "حذفاخطار": "unwarn",
    "del": "del",
    "delete": "del",
    "حذف": "del",
    "setwelcome": "setwelcome",
    "تنظیمخوشامد": "setwelcome",
    "خوشامد": "setwelcome",
    "lock": "lock",
    "قفل": "lock",
    "unlock": "unlock",
    "آنقفل": "unlock",
    "بازکردن": "unlock",
    "settings": "settings",
    "تنظیمات": "settings",
    "panel": "panel",
    "پنل": "panel",
    "help": "help",
    "راهنما": "help",
    "start": "help",
}

Handler = Callable[["Bot", str, "Message", list[str]], Awaitable[None]]


def _target(bot: Bot, chat_id: str, msg: Message, args: list[str]) -> str | None:
    if args:
        return args[0]
    if msg.reply_to_message_id:
        return bot.recent_sender(chat_id, msg.reply_to_message_id)
    return None


async def _ban(bot: Bot, chat_id: str, msg: Message, args: list[str]) -> None:
    target = _target(bot, chat_id, msg, args)
    if not target:
        await bot.reply(chat_id, msg, "کاربر را مشخص کنید: /ban آیدی — یا روی پیام او ریپلای کنید.")
        return
    if await bot.is_admin(chat_id, target):
        await bot.reply(chat_id, msg, "این کاربر مدیر گروه است.")
        return
    if await bot.ban(chat_id, target):
        await bot.reply(chat_id, msg, f"⛔ کاربر {target} مسدود شد.")
    else:
        await bot.reply(
            chat_id, msg, "مسدود کردن انجام نشد. دسترسی «مسدود کردن عضو» را به ربات بدهید."
        )


async def _unban(bot: Bot, chat_id: str, msg: Message, args: list[str]) -> None:
    target = _target(bot, chat_id, msg, args)
    if not target:
        await bot.reply(chat_id, msg, "کاربر را مشخص کنید: /unban آیدی")
        return
    if await bot.unban(chat_id, target):
        await bot.reply(chat_id, msg, f"✅ مسدودی کاربر {target} برداشته شد.")
    else:
        await bot.reply(chat_id, msg, "رفع مسدودی انجام نشد.")


async def _mute(bot: Bot, chat_id: str, msg: Message, args: list[str]) -> None:
    target = _target(bot, chat_id, msg, args)
    if not target:
        await bot.reply(chat_id, msg, "کاربر را مشخص کنید: /mute آیدی — یا ریپلای کنید.")
        return
    if await bot.is_admin(chat_id, target):
        await bot.reply(chat_id, msg, "این کاربر مدیر گروه است.")
        return
    group = await bot.db.get_group(chat_id)
    minutes = group.mute_minutes
    if len(args) > 1 and args[1].isdigit():
        minutes = max(1, int(args[1]))
    if await bot.mute(chat_id, target, minutes):
        await bot.reply(chat_id, msg, f"🔇 کاربر {target} برای {minutes} دقیقه سکوت شد.")
    else:
        await bot.reply(chat_id, msg, "سکوت انجام نشد. دسترسی «مسدود کردن عضو» را به ربات بدهید.")


async def _unmute(bot: Bot, chat_id: str, msg: Message, args: list[str]) -> None:
    target = _target(bot, chat_id, msg, args)
    if not target:
        await bot.reply(chat_id, msg, "کاربر را مشخص کنید: /unmute آیدی")
        return
    await bot.db.unmute(chat_id, target)
    bot.reset_flood(chat_id, target)
    if await bot.unban(chat_id, target):
        await bot.reply(chat_id, msg, f"✅ سکوت کاربر {target} برداشته شد.")
    else:
        await bot.reply(chat_id, msg, "پایان سکوت انجام نشد.")


async def _warn(bot: Bot, chat_id: str, msg: Message, args: list[str]) -> None:
    target = _target(bot, chat_id, msg, args)
    if not target:
        await bot.reply(chat_id, msg, "کاربر را مشخص کنید: /warn آیدی — یا ریپلای کنید.")
        return
    if await bot.is_admin(chat_id, target):
        await bot.reply(chat_id, msg, "این کاربر مدیر گروه است.")
        return
    await bot.warn(chat_id, target, "اخطار از طرف مدیر گروه")


async def _unwarn(bot: Bot, chat_id: str, msg: Message, args: list[str]) -> None:
    target = _target(bot, chat_id, msg, args)
    if not target:
        await bot.reply(chat_id, msg, "کاربر را مشخص کنید: /unwarn آیدی")
        return
    await bot.db.reset_warnings(chat_id, target)
    await bot.reply(chat_id, msg, f"✅ اخطارهای کاربر {target} پاک شد.")


async def _del(bot: Bot, chat_id: str, msg: Message, args: list[str]) -> None:
    target = msg.reply_to_message_id
    if not target:
        await bot.reply(chat_id, msg, "روی پیامی که می‌خواهید حذف شود ریپلای کنید.")
        return
    if await bot.delete(chat_id, target):
        await bot.delete(chat_id, msg.message_id)
    else:
        await bot.reply(chat_id, msg, "حذف انجام نشد. دسترسی حذف پیام را به ربات بدهید.")


async def _setwelcome(bot: Bot, chat_id: str, msg: Message, args: list[str]) -> None:
    text = " ".join(args).strip()
    if not text:
        group = await bot.db.get_group(chat_id)
        current = group.welcome_text or "سلام {name} عزیز! به گروه خوش آمدی 🌹"
        await bot.reply(
            chat_id,
            msg,
            f"متن خوش‌آمد فعلی:\n{current}\n\nبرای تغییر:\n/setwelcome سلام {{name}} عزیز، خوش آمدی",
        )
        return
    await bot.db.update_group(chat_id, welcome_text=text, welcome=True)
    await bot.reply(chat_id, msg, f"✅ متن خوش‌آمد ذخیره شد:\n{text}")


async def _lock(bot: Bot, chat_id: str, msg: Message, args: list[str]) -> None:
    await bot.db.update_group(chat_id, locked=True)
    await bot.reply(chat_id, msg, "🔒 گروه قفل شد. فقط مدیران می‌توانند پیام بفرستند.")


async def _unlock(bot: Bot, chat_id: str, msg: Message, args: list[str]) -> None:
    await bot.db.update_group(chat_id, locked=False)
    await bot.reply(chat_id, msg, "🔓 گروه باز شد.")


async def _settings(bot: Bot, chat_id: str, msg: Message, args: list[str]) -> None:
    group = await bot.db.get_group(chat_id)
    admins = await bot.db.list_admins(chat_id)
    lines = [
        panel.panel_text(group),
        "",
        f"مدیران ثبت‌شده: {len(admins)}",
    ]
    await bot.reply(chat_id, msg, "\n".join(lines))


async def _panel(bot: Bot, chat_id: str, msg: Message, args: list[str]) -> None:
    group = await bot.db.get_group(chat_id)
    await bot.send(
        chat_id, panel.panel_text(group), inline_keypad=panel.panel_keypad(group)
    )


async def _help(bot: Bot, chat_id: str, msg: Message, args: list[str]) -> None:
    await bot.reply(chat_id, msg, HELP_TEXT)


HANDLERS: dict[str, Handler] = {
    "ban": _ban,
    "unban": _unban,
    "mute": _mute,
    "unmute": _unmute,
    "warn": _warn,
    "unwarn": _unwarn,
    "del": _del,
    "setwelcome": _setwelcome,
    "lock": _lock,
    "unlock": _unlock,
    "settings": _settings,
    "panel": _panel,
    "help": _help,
}

# Commands that anyone may use.
PUBLIC = {"help"}


async def run(bot: Bot, chat_id: str, msg: Message, command: str, args: list[str]) -> None:
    handler = HANDLERS.get(command)
    if handler is None:
        return
    if command not in PUBLIC:
        bootstrap = command in {"panel", "settings"}
        if not await bot.require_admin(chat_id, msg, bootstrap=bootstrap):
            return
    await handler(bot, chat_id, msg, args)

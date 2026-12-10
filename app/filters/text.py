"""Text filters: advertising links and mass mentions."""

from __future__ import annotations

import re

_TLDS = (
    "com|ir|net|org|info|me|io|co|xyz|shop|site|online|app|dev|link|ly|tv|ru|de|uk|ca|"
    "tk|ml|ga|cf|gq|top|biz|pro|club|store|live|fun|space|website|press|icu|cyou|sbs|"
    "art|blog|news|page|tech|world|today|email|group|chat|social|cloud|digital"
)

URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
DOMAIN_RE = re.compile(rf"(?<![\w@.-])(?:[\w-]+\.)+(?:{_TLDS})\b", re.IGNORECASE)
USERNAME_RE = re.compile(r"(?<![\w@.])@[A-Za-z0-9_]{4,}")
MASS_RE = re.compile(r"@(?:all|here|everyone|channel)\b", re.IGNORECASE)
MASS_WORDS_RE = re.compile(r"(?:همه\s+اعضا|همه\s+کاربران)", re.IGNORECASE)


def has_link(text: str) -> bool:
    if not text:
        return False
    return bool(URL_RE.search(text) or DOMAIN_RE.search(text) or USERNAME_RE.search(text))


def has_mass_mention(text: str) -> bool:
    if not text:
        return False
    return bool(MASS_RE.search(text) or MASS_WORDS_RE.search(text))

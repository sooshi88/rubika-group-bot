"""Filter tests."""

from __future__ import annotations

import pytest

from app.filters.text import has_link, has_mass_mention


@pytest.mark.parametrize(
    "text",
    [
        "سلام https://example.com",
        "www.spam.ir",
        "خرید از shop.ir",
        "تلگرام ما @myspamchannel",
        "join t.me/whatever",
    ],
)
def test_links_detected(text):
    assert has_link(text) is True


@pytest.mark.parametrize(
    "text",
    ["سلام خوبی؟", "قیمت ۱۲۳۴ تومان", "فایل 1.5 مگابایت", "v1.2.3", ""],
)
def test_normal_text_is_not_a_link(text):
    assert has_link(text) is False


@pytest.mark.parametrize("text", ["@all بیایید", "@here", "سلام @everyone", "همه اعضا"])
def test_mass_mentions_detected(text):
    assert has_mass_mention(text) is True


def test_plain_text_has_no_mass_mention():
    assert has_mass_mention("سلام به همه دوستان") is False

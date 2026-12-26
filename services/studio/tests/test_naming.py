"""WEB-062: which words of a message are the company's name when no AI reads it. A sentence about the business is no name."""
from __future__ import annotations

import pytest

from services.studio import apphost
from services.studio.naming import name_in
from test_apphost import say
from test_apphost_free_text import ai, host, session  # noqa: F401

ABOUT = ["We are a trading company", "We sell tiles in Dubai", "Our CR is Riyadh", "WE ARE A TRADING COMPANY", "we're a small family shop", "We are traders in Riyadh", "I run a restaurant", "I'm the owner of a shop", "We sell boats and parts", "Hello, we are a factory",
         "Our company is a distributor", "our company sells food", "It's a trading company", "a trading company in Dubai", "We have 3 branches", "we are in Dubai", "we are based in Cairo", "My business is retail",
         "نحن شركة تجارية", "نحن شركة تجارية في دبي", "إحنا شركة تجارة", "أنا صاحب مطعم", "شركتنا تبيع الأثاث", "عندنا محل صغير", "لدينا ثلاثة فروع", "نبيع قطع الغيار", "نحن تجار جملة",
         "مرحبا، نحن شركة توزيع", "نحن في الرياض", "ونحن شركة صغيرة", "نحن نبيع الأثاث"]
NAMES = {"Al Noor Trading": "Al Noor Trading", "We're Al Noor Trading": "Al Noor Trading", "we are Al Noor Trading in Dubai": "Al Noor Trading", "Our company is called Al Noor Trading.": "Al Noor Trading",
         "our name is Al Noor": "Al Noor", "The company's name is Blue Window": "Blue Window", "We Love Coffee": "We Love Coffee", "A One Trading": "A One Trading", "We're The Tile House, we sell tiles": "The Tile House", "We are Smith and Sons with 2 branches": "Smith and Sons", "We are Al Noor and we sell tiles": "Al Noor",
         "Hello Coffee House": "Hello Coffee House",
         "Our Kitchen LLC": "Our Kitchen LLC", "May I Foods": "May I Foods", "It Works": "It Works", "Trading Company": "Trading Company", "sample trading co.": "sample trading co.", "I": "I",
         "النور للتجارة": "النور للتجارة", "نحن النور للتجارة": "النور للتجارة", "نحن شركة النور للتجارة": "شركة النور للتجارة", "اسم شركتنا النور للتجارة": "النور للتجارة", "شركتنا اسمها رائد": "رائد",
         "شركة رائد للتجارة": "شركة رائد للتجارة", "نحن السحاب في دبي": "السحاب", "عندنا": "عندنا"}


@pytest.mark.parametrize("text", ABOUT)
def test_a_sentence_about_the_business_is_no_name(text):
    assert name_in(text) is None


@pytest.mark.parametrize("text", NAMES)
def test_a_name_is_taken_alone_or_out_of_a_sentence_that_gives_it(text):
    assert name_in(text) == NAMES[text]


@pytest.mark.parametrize("typed,names", [("Al Noor / النور", ("Al Noor", "النور")), ("النور / Al Noor", ("Al Noor", "النور")), ("Al Noor", ("Al Noor", "Al Noor")), ("Al Noor / Blue", ("Al Noor", "Blue"))])
def test_each_name_goes_to_its_own_language(typed, names):
    values = apphost.NamePort().extract({"untrusted_text": typed, "question": {"id": "q_company_name"}})["values"]
    assert (values["name_en"], values["name_ar"]) == names


@pytest.mark.parametrize("locale,text,name", [("en", "We are a trading company", "Al Noor Trading"), ("ar", "نحن شركة تجارية", "النور للتجارة")])
def test_with_the_ai_down_such_a_sentence_is_not_offered_as_the_name(host, locale, text, name):  # noqa: F811
    words = apphost.LABELS[locale]
    say(host, "hello", locale=locale)
    reply = say(host, text, locale=locale)
    assert text not in reply and words["needed"] in reply and session(host).answers == {}
    assert name in say(host, name, locale=locale) and say(host, "yes" if locale == "en" else "نعم", locale=locale)
    assert session(host).answers["q_company_name"]["values"]["name_en"] == name

"""OPR-025: Arabic and English search keys."""
import pytest

from search.normalise import MAX_TERMS, NORMALISER_VERSION, clean, key, matches, terms, words


@pytest.mark.parametrize("variant", ["أحمد", "إحمد", "آحمد", "ٱحمد", "احمد", "أَحْمَد", "أحــمد", "‏أحمد‎"])
def test_alef_diacritics_tatweel_and_controls_fold(variant):
    assert key(variant) == "احمد"


def test_controls_inside_a_word_are_dropped_not_spaced():
    assert key("أح\u202eمد") == key("أح\u2067مد") == key("أح\u200bمد") == "احمد"  # kills a mutant without _BIDI


def test_clean_removes_controls_for_display_only():
    assert clean("Sara\u202e evil\u200b") == "Sara evil" and clean(5) == 5 and clean("أَحمد") == "أَحمد"
    assert clean({"a": ["x\u202ey", {"b": "\u2066z"}], "n": 1}) == {"a": ["xy", {"b": "z"}], "n": 1}


def test_ta_marbuta_alef_maqsura_farsi_letters_and_digits():
    assert key("مدرسة") == key("مدرسه")
    assert key("مصطفى") == key("مصطفي") == key("مصطفی")
    assert key("كتاب") == key("کتاب")
    assert key("فاتورة ١٢٣") == key("فاتوره ۱۲۳") == "فاتوره 123"


def test_hamza_on_waw_and_ya_is_kept():
    assert key("مسؤول") != key("مسوول")
    assert key("قائمة") != key("قايمة")


def test_latin_casefold_punctuation_and_presentation_forms():
    assert key("  ACME-Trading, L.L.C. ") == "acme trading l l c"
    assert key("ﻻ") == "لا"  # lam-alef ligature (NFKC)
    assert key(None) == "" and key(5) == ""


def test_terms_limits_fail_closed():
    assert terms("أحمد  احمد Sara") == (("احمد",), ("sara",))
    assert terms("الشركة") == (("الشركه", "شركه"),)  # the original kept beside the bare form
    assert terms("ال") == () and terms("أل") == () and terms("ال سارة") == ()  # the article alone is no wildcard
    assert terms("الال") == () and terms("ألال") == ()  # nor a word whose bare form is the article
    assert terms("") == () and terms("   ") == () and terms("،،") == ()
    assert terms("x" * 201) == ()
    assert terms(" ".join(f"w{i}" for i in range(MAX_TERMS + 1))) == ()
    assert terms("a" * 65) == () and terms("ab " + "c" * 65) == ()  # a kept term over 64 letters refuses the query
    assert terms("a") == () and terms("و") == () and terms("a b") == ()  # nothing left after dropping fragments


def test_one_letter_fragments_are_dropped_not_refused():
    assert terms("ab c") == (("ab",),)
    assert terms("INV-2026-1") == (("inv",), ("2026",))
    assert terms("a@b.com") == (("com",),)
    assert terms("O'Brien") == (("brien",),)
    assert terms("أحمد و سارة") == (("احمد",), ("ساره",))
    assert terms("فاتورة رقم 5") == (("فاتوره",), ("رقم",))
    assert terms("ال سارة") == () and terms("و ال") == ()  # the article is still refused, dropped fragments or not
    assert terms(" ".join(f"w{i}" for i in range(MAX_TERMS)) + " x y") != ()  # fragments do not count to the limit


@pytest.mark.parametrize("ch", [0x2061, 0x2064, 0x206A, 0x206F, 0xFFF9, 0xFFFB])
def test_invisible_operators_format_and_annotation_controls_are_dropped(ch):
    assert clean(f"Sa{chr(ch)}ra") == "Sara" and key(f"أح{chr(ch)}مد") == "احمد"


def test_matches_is_prefix_and_all_terms():
    k = key("شركة النور للتجارة")
    assert matches(terms("النو"), k) and matches(terms("شركه النور"), k)
    assert matches(terms("نور"), k) and matches(terms("الشركة"), key("شركة"))  # leading ال optional
    assert not matches(terms("جارة"), k) and not matches(terms("ركة"), k)  # prefix of a word, not any substring
    assert not matches(terms("النور سارة"), k)
    assert not matches((), k)


@pytest.mark.parametrize("word", ["إلغاء", "إلكتروني", "إلهام"])
def test_words_that_start_with_the_article_letters_keep_their_original_term(word):
    stored = key(f"طلب {word}")
    assert matches(terms(word), stored)
    assert terms(word)[0][0] in stored.split()  # a column-only backend (no bare forms) still finds it


def test_casefold_before_dropping_marks():
    assert key("İstanbul") == "istanbul" and key("STRASSE") == key("straße")


@pytest.mark.parametrize("stored,query", [("مؤسسة للتجارة", "تجارة"), ("والشركة", "شركة"), ("بالبنك", "بنك"),
                                          ("كالذهب", "ذهب"), ("فالمدير", "مدير"), ("شركة النور للتجارة", "تجار")])
def test_stored_words_after_a_prefixed_article_also_count_bare(stored, query):
    assert matches(terms(query), key(stored))


def test_prefixed_article_forms_are_stored_side_only_and_keep_two_letters():
    assert terms("للتجارة") == (("للتجاره",),)  # the query side is unchanged
    assert words("وال") == {"وال"} and words("والد") == {"والد"} and words("لله") == {"لله"}
    assert words("للتجاره") == {"للتجاره", "تجاره"} and NORMALISER_VERSION == 2

"""OPR-025: Arabic and English search keys."""
import pytest

from search.normalise import MAX_TERMS, key, matches, terms


@pytest.mark.parametrize("variant", ["أحمد", "إحمد", "آحمد", "ٱحمد", "احمد", "أَحْمَد", "أحــمد", "‏أحمد‎"])
def test_alef_diacritics_tatweel_and_controls_fold(variant):
    assert key(variant) == "احمد"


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
    assert terms("أحمد  احمد Sara") == ("احمد", "sara")
    assert terms("") == () and terms("   ") == () and terms("،،") == ()
    assert terms("x" * 201) == ()
    assert terms(" ".join(f"w{i}" for i in range(MAX_TERMS + 1))) == ()
    assert terms("a" * 65) == () and terms("ab c") == ()  # a one-letter term is refused


def test_matches_is_prefix_and_all_terms():
    k = key("شركة النور للتجارة")
    assert matches(terms("النو"), k) and matches(terms("شركه النور"), k)
    assert matches(terms("نور"), k) and matches(terms("الشركة"), key("شركة"))  # leading ال optional
    assert not matches(terms("تجار"), k)  # prefix of a word, not any substring
    assert not matches(terms("النور سارة"), k)
    assert not matches((), k)


def test_casefold_before_dropping_marks():
    assert key("İstanbul") == "istanbul" and key("STRASSE") == key("straße")

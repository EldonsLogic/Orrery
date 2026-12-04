"""DSC-020 (Q-93): NFKC first in the comparison copy; the full UTS #39 confusables table is vendored,
pinned by SHA-256, and the connector layer refuses to run on a missing or altered table."""
import hashlib
from pathlib import Path

import pytest

from connectors import confusables as C
from connectors.sanitise import comparison_copy, script_flags, skeleton

DIR = Path(C.__file__).resolve().parent / "confusables"


def test_vendored_files_and_provenance_exist():
    for name in ("confusables.txt", "LICENSE-UNICODE.txt", "PROVENANCE.md"):
        assert (DIR / name).is_file(), name
    prov = (DIR / "PROVENANCE.md").read_text(encoding="utf-8")
    assert C.TABLE_SHA256 in prov and "https://www.unicode.org/Public/security/latest/confusables.txt" in prov
    assert "Unicode License V3" in prov and "2026-12-03" in prov
    assert "UNICODE LICENSE V3" in (DIR / "LICENSE-UNICODE.txt").read_text(encoding="utf-8")


def test_pinned_hash_matches_the_file_and_the_table_is_the_full_one():
    assert hashlib.sha256((DIR / "confusables.txt").read_bytes()).hexdigest() == C.TABLE_SHA256
    t = C.table()
    assert len(t) > 6000 and C.UNICODE_VERSION == "18.0.0"
    assert t[ord("а")] == "a" and t[ord("ο")] == "o"  # Cyrillic a, Greek omicron


def test_refuses_missing_table(tmp_path):
    with pytest.raises(C.ConfusablesError) as e:
        C.load_table(tmp_path / "nope.txt", C.TABLE_SHA256)
    assert e.value.code == "CON-020"


def test_refuses_mismatched_table(tmp_path):
    p = tmp_path / "confusables.txt"
    p.write_bytes((DIR / "confusables.txt").read_bytes() + b"0041 ;\t0042 ;\tMA\n")
    with pytest.raises(C.ConfusablesError) as e:
        C.load_table(p, C.TABLE_SHA256)
    assert e.value.code == "CON-021"


def test_refuses_malformed_line_even_with_matching_hash(tmp_path):
    p = tmp_path / "confusables.txt"
    p.write_bytes(b"# Version: 18.0.0\nZZZZ ;\t0042 ;\tMA\n")
    with pytest.raises(C.ConfusablesError) as e:
        C.load_table(p, hashlib.sha256(p.read_bytes()).hexdigest())
    assert e.value.code == "CON-022"


def test_skeleton_uses_the_full_table_beyond_the_old_subset():
    assert skeleton("pаypal") == "paypal"          # Cyrillic a
    assert skeleton("ıdentity") == "identity"        # dotless i: in the full data, not in the old subset
    assert skeleton("m") == skeleton("rn")           # UTS #39 prototype of m is rn
    assert skeleton("paypal") == "paypal"


def test_confusable_flag_for_lookalike_of_protected_name():
    assert "confusable" in script_flags("pаypal", ("paypal",))
    assert "confusable" not in script_flags("paypal", ("paypal",))


def test_comparison_copy_applies_nfkc_first():
    assert comparison_copy("ﷲ") == "الله"            # presentation form folded
    assert comparison_copy("ｉｇｎｏｒｅ") == "ignore"
    assert comparison_copy("①②") == "12"
    assert comparison_copy("ﬁnal") == "final"         # ligature
    assert comparison_copy("مُحَمَّد ١٢٣") == "محمد 123"  # existing folds still apply after NFKC


def test_display_copy_is_never_changed_by_the_comparison_copy():
    s = "ﷲ ｉｇｎｏｒｅ"
    comparison_copy(s)
    assert s == "ﷲ ｉｇｎｏｒｅ"


def test_review464_all_cyrillic_and_case_variants_are_flagged():
    assert "confusable" in script_flags("АСМЕ", ("acme",))  # all Cyrillic upper-case look-alike
    assert "confusable" in script_flags("іnvoice", ("Invoice",))
    assert script_flags("acme", ("acme", "ACME")) == []  # the real name is never flagged


def test_review464_colliding_protected_skeletons_are_all_kept():
    # "rn" and "m" share a skeleton; the second protected name must not overwrite the first
    assert script_flags("rn", ("m", "rn")) == [] and script_flags("m", ("m", "rn")) == []
    assert "confusable" in script_flags("rn", ("m",))

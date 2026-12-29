"""The length of a VAT number follows the country (WEB-062, ADR-0170 Proposed): code asks `instantiate.vat_number_digits`. A second length
written somewhere else merges without a conflict and loses the numbers of a country, so every such place is named here."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
# "[0-9]{15}", "\d{9}", "vat_number": 15
OWN_LENGTH = re.compile(r"(?:\[0-9\]|\\d)\{(?:9|15)\}|vat_?number\W{1,6}(?:9|15)\b", re.I)
KNOWN = {
    ("services/discovery/blueprintmap/engine.py", "[0-9]{15}"): "an import knows no country; another length goes to a person",
    ("services/studio/apphost.py", r"\d{15}"): "asks only whether a message is about the number; nine digits without a word for it can be a phone number",
    ("services/discovery/interview/free_text.py", "VAT_NUMBER = 15"): "inside a sentence nine digits can be a phone number; alone they are read",
}


def test_no_other_place_has_its_own_length():
    found = [(p.relative_to(ROOT).as_posix(), hit) for folder in ("services", "web/app/src") for p in sorted((ROOT / folder).rglob("*"))
             if p.suffix in (".py", ".json", ".ts", ".tsx") and "tests" not in p.parts and "node_modules" not in p.parts and ".test." not in p.name
             for hit in OWN_LENGTH.findall(p.read_text(encoding="utf-8"))]
    assert sorted(found) == sorted(KNOWN), "ask instantiate.vat_number_digits(country), or name the place in KNOWN with its reason"

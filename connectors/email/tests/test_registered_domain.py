"""DSC-026, ADR-0163: which domain a company registered, from the pinned public suffix list."""

import hashlib
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from email_connector import registered_domain as R  # noqa: E402

FOLDER = R.LIST_PATH.parent

# The public tests of the list's authors (tests/test_psl.txt at the pinned commit, CC0), in punycode where they are not
# ASCII, and the endings of our four countries. None: the name is an ending itself, so nobody registered it.
CASES = {
    "example.com": "example.com", "b.example.com": "example.com", "a.b.example.com": "example.com",
    "uk.com": None, "example.uk.com": "example.uk.com", "a.b.example.uk.com": "example.uk.com",
    "c.mm": None, "b.c.mm": "b.c.mm", "a.b.c.mm": "b.c.mm",
    "test.ck": None, "b.test.ck": "b.test.ck", "www.ck": "www.ck", "www.www.ck": "www.ck",
    "c.kobe.jp": None, "a.b.c.kobe.jp": "b.c.kobe.jp", "www.city.kobe.jp": "city.kobe.jp",
    "k12.ak.us": None, "www.test.k12.ak.us": "test.k12.ak.us",
    "xn--55qx5d.cn": None, "www.xn--85x722f.xn--55qx5d.cn": "xn--85x722f.xn--55qx5d.cn",
    "co.uk": None, "shop.example.co.uk": "example.co.uk",
    "com.sa": None, "sa": None, "news.example.com.sa": "example.com.sa", "news.example.sa": "example.sa",
    "sa.com": None, "news.example.sa.com": "example.sa.com",
    "co.ae": None, "news.example.ae": "example.ae", "com.eg": None, "news.example.com.eg": "example.com.eg",
    "com.qa": None, "news.example.qa": "example.qa",
    "news.example.xn--mgberp4a5d4ar": "example.xn--mgberp4a5d4ar", "xn--wgbh1c": None,
}


@pytest.mark.parametrize("name", CASES)
def test_the_registered_domain_is_the_label_below_the_longest_ending(name):
    assert R.registered_domain(name) == CASES[name]


@pytest.mark.parametrize("name", ["example.test", "example.con", "localhost", "news.example.local", "10.0.0.1", "", "."])
def test_an_ending_that_is_not_on_the_list_is_no_domain(name):
    """The list's own default rule would take any last label for an ending: a typing mistake would pass."""
    with pytest.raises(R.UnknownEnding):
        R.registered_domain(name)


@pytest.fixture
def other_list(tmp_path, monkeypatch):
    def use(content):
        path = tmp_path / "list.dat"
        if content is not None:
            path.write_bytes(content)
        monkeypatch.setattr(R, "LIST_PATH", path)
        R._rules.cache_clear()
    yield use
    R._rules.cache_clear()


@pytest.mark.parametrize("change", [lambda raw: None, lambda raw: b"", lambda raw: raw[:-1], lambda raw: raw + b"evil\n",
                                    lambda raw: raw.replace(b"\ncom.sa\n", b"\n"), lambda raw: b"\xff" + raw])
def test_a_list_that_is_missing_or_changed_is_refused_and_read_again_the_next_time(other_list, change):
    raw = R.LIST_PATH.read_bytes()
    other_list(change(raw))
    for _ in range(2):
        with pytest.raises(R.ListUnreadable):
            R.registered_domain("example.com.sa")
    other_list(raw)
    assert R.registered_domain("example.com.sa") == "example.com.sa"


def test_the_copy_the_hash_and_the_provenance_agree_and_the_licence_is_there():
    raw, provenance = R.LIST_PATH.read_bytes(), (FOLDER / "PROVENANCE.md").read_text(encoding="utf-8")
    assert hashlib.sha256(raw).hexdigest() == R.LIST_SHA256 and R.LIST_SHA256 in provenance
    text = raw.decode("utf-8")
    for line in ("VERSION", "COMMIT"):
        assert re.search(r"^// %s: (\S+)$" % line, text, re.M).group(1) in provenance
    assert "Mozilla Public License Version 2.0" in (FOLDER / "LICENSE-MPL-2.0.txt").read_text(encoding="utf-8")
    register = (Path(__file__).parents[3] / "docs/legal/licence-register.md").read_text(encoding="utf-8")
    assert R.LIST_SHA256 in register

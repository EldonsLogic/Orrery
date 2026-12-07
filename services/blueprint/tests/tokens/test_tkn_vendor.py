"""Q-65: the resolver runs on a pinned copy of the brand tools under tokens/vendor; nothing under docs/ is read at runtime.

Tests may read docs/brand to check the pinned copy has not drifted from its source."""
import builtins
import filecmp
from pathlib import Path

import pytest

from conftest import REPO
from tokens import brand_tools as B

VENDOR = Path(B.__file__).resolve().parent / "vendor"
PINNED = [
    ("tools/themelib.py", "docs/brand/tools/themelib.py"),
    ("tools/derive_tenant_theme.py", "docs/brand/tools/derive_tenant_theme.py"),
    ("tokens/tokens.json", "docs/brand/tokens/tokens.json"),
]


@pytest.mark.parametrize("vendored,source", PINNED)
def test_vendored_copy_is_byte_identical_to_docs(vendored, source):
    v, s = VENDOR / vendored, REPO / source
    assert v.is_file() and s.is_file()
    assert v.read_bytes() == s.read_bytes(), f"{vendored} drifted from {source}: copy the file again (see tokens/vendor/README.md)"
    assert filecmp.cmp(v, s, shallow=False)


def test_tools_dir_is_the_vendored_copy():
    assert B.TOOLS_DIR.resolve() == (VENDOR / "tools").resolve()


def test_resolver_reads_nothing_under_docs(monkeypatch):
    docs = (REPO / "docs").resolve()
    opened = []
    real_open = builtins.open
    real_read_text = Path.read_text

    def spy_open(file, *a, **kw):
        if isinstance(file, (str, Path)):
            opened.append(Path(file).resolve())
        return real_open(file, *a, **kw)

    def spy_read_text(self, *a, **kw):
        opened.append(self.resolve())
        return real_read_text(self, *a, **kw)

    monkeypatch.setattr(B, "_loaded", None)
    monkeypatch.setattr(builtins, "open", spy_open)
    monkeypatch.setattr(Path, "read_text", spy_read_text)
    T, D = B.load()
    B.v1_base()
    d = B.derive_colours("#0F766E", "#E07A5F")
    assert d.ok
    monkeypatch.undo()
    vendor = VENDOR.resolve()
    for mod in (T, D):
        p = Path(mod.__file__).resolve()
        assert vendor in p.parents and docs not in p.parents
    assert Path(T.ROOT).resolve() == vendor
    assert opened, "expected the tools to read tokens.json"
    assert all(docs not in p.parents for p in opened), [str(p) for p in opened if docs in p.parents]
    assert (vendor / "tokens" / "tokens.json") in opened

"""Q-65: the resolver runs on a pinned copy of the brand tools under tokens/vendor; nothing under docs/ is read at runtime.

Tests may read docs/brand to check the pinned copy has not drifted from its source."""
import builtins
import filecmp
import io
from pathlib import Path

import pytest

from conftest import REPO
from tokens import brand_tools as B

VENDOR = Path(B.__file__).resolve().parent / "vendor"
PINNED = [
    ("tools/themelib.py", "docs/brand/tools/themelib.py"),
    ("tools/derive_tenant_theme.py", "docs/brand/tools/derive_tenant_theme.py"),
    ("tokens/tokens.json", "docs/brand/tokens/tokens.json"),
    ("tools/build_icons.py", "docs/brand/tools/build_icons.py"),
    ("tools/build_tenant_icons.py", "docs/brand/tools/build_tenant_icons.py"),
]


@pytest.mark.parametrize("vendored,source", PINNED)
def test_vendored_copy_is_byte_identical_to_docs(vendored, source):
    v, s = VENDOR / vendored, REPO / source
    assert v.is_file() and s.is_file()
    assert v.read_bytes() == s.read_bytes(), f"{vendored} drifted from {source}: copy the file again (see tokens/vendor/README.md)"
    assert filecmp.cmp(v, s, shallow=False)


def test_tools_dir_is_the_vendored_copy():
    assert B.TOOLS_DIR.resolve() == (VENDOR / "tools").resolve()


def spy_on_reads(monkeypatch):
    """Records the path of every file opened through open, io.open or the Path read methods."""
    opened = []

    def wrap(owner, name):
        real = getattr(owner, name)

        def spy(file, *a, **kw):
            if isinstance(file, (str, Path)):
                opened.append(Path(file).resolve())
            return real(file, *a, **kw)

        monkeypatch.setattr(owner, name, spy)

    for owner, name in [(builtins, "open"), (io, "open"), (Path, "open"), (Path, "read_text"), (Path, "read_bytes")]:
        wrap(owner, name)
    return opened


def _read(how, path):
    if how == "Path.read_text":
        path.read_text(encoding="utf-8")
    elif how == "Path.read_bytes":
        path.read_bytes()
    else:
        opener = {"open": lambda: open(path, "rb"), "io.open": lambda: io.open(path, "rb"), "Path.open": lambda: path.open("rb")}
        opener[how]().close()


@pytest.mark.parametrize("how", ["open", "io.open", "Path.open", "Path.read_text", "Path.read_bytes"])
def test_read_spy_sees_every_read_path(monkeypatch, how):
    target = VENDOR / "tokens" / "tokens.json"
    opened = spy_on_reads(monkeypatch)
    _read(how, target)
    monkeypatch.undo()
    assert target.resolve() in opened


def test_resolver_reads_nothing_under_docs(monkeypatch):
    docs = (REPO / "docs").resolve()
    opened = spy_on_reads(monkeypatch)
    monkeypatch.setattr(B, "_loaded", None)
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

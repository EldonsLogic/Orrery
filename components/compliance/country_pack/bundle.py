"""In-memory pack bundle (CMP-041, ADR-0071 1.1 and 1.2): each pack file is read once, then never again.

The loader reads the closed file set of one pack version into a `PackBundle` of exact bytes before any check
runs; the go-live gate, certification and evidence checks read those bytes only, so a file changed on disk
after the read cannot change the verdict (ADR-0071 threat T10). A file that is absent or cannot be read is
recorded, never raised here: whether it refuses stays the caller's rule, so sandbox and test loads of a pack
without companion records behave as before. Extra files in the version directory are not read; refusing
them (`file_set_invalid`) belongs to the signed store path (CMP-042).
"""

from __future__ import annotations

from dataclasses import dataclass
import io
import os
from pathlib import Path
import stat
from types import MappingProxyType
from typing import Any, Mapping

from .strict_json import loads_strict

# The closed file set (ADR-0071 1.1); `strings.json` only where the version has one.
BUNDLE_FILES = ("pack.json", "manifest.json", "evidence.json", "strings.json")
# No symlink at the last path component, no blocking open of a FIFO, no descriptor leaked to a child.
_OPEN_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_CLOEXEC", 0)


def read_file_once(path: Path) -> bytes:
    """Read one regular file by a single open; raise OSError if absent, a symlink or not a regular file."""
    fd = os.open(path, _OPEN_FLAGS)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("not a regular file")
        with os.fdopen(fd, "rb", closefd=False) as handle:
            return handle.read()
    finally:
        os.close(fd)


def decode(data: bytes) -> str:
    """UTF-8 text with `read_text`'s newline handling, so parse results and messages match the old reads."""
    return io.TextIOWrapper(io.BytesIO(data), encoding="utf-8").read()


@dataclass(frozen=True)
class PackBundle:
    """Exact bytes of one pack version's files, or why each could not be read. Immutable once built.

    `directory` is where the files were read from; it names the pack in diagnostics and is never read again.
    A file in neither `contents` nor `unreadable` was absent.
    """

    directory: Path
    contents: Mapping[str, bytes]
    unreadable: Mapping[str, str]

    def present(self, name: str) -> bool:
        """Whether the file existed at read time, readable or not."""
        return name in self.contents or name in self.unreadable

    def text(self, name: str) -> str:
        """The file decoded as `Path.read_text(encoding="utf-8")` would; OSError if absent or unreadable."""
        if name not in self.contents:
            raise OSError(self.unreadable.get(name, f"{name}: absent"))
        return decode(self.contents[name])

    def parse(self, name: str) -> Any:
        """A fresh strict parse of the file (`loads_strict`), so no caller can change what another sees."""
        return loads_strict(self.text(name))


def read_bundle(directory: Path, *, pack_bytes: bytes | None = None) -> PackBundle:
    """Read every present file of the closed set once; `pack_bytes` reuses a `pack.json` already read."""
    directory = Path(directory)
    contents: dict[str, bytes] = {}
    unreadable: dict[str, str] = {}
    for name in BUNDLE_FILES:
        if name == "pack.json" and pack_bytes is not None:
            contents[name] = bytes(pack_bytes)
            continue
        try:
            contents[name] = read_file_once(directory / name)
        except FileNotFoundError:
            continue  # absent; a dangling symlink is ELOOP under O_NOFOLLOW, so it is recorded below
        except OSError as exc:  # unreadable, a symlink or not a regular file: recorded, never read again
            unreadable[name] = f"{name}: {exc.strerror or exc}"
    return PackBundle(directory, MappingProxyType(contents), MappingProxyType(unreadable))

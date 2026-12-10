"""In-memory pack bundle tests (CMP-041; ADR-0071 tests CMP39-T24, T25, T45).

Each pack file is opened once per load, the gate reads only the bundle, a file changed after the read
cannot change the verdict, and missing, extra, symlinked or non-regular files behave as stated below.
Opens are counted with an audit hook, so every way of opening a file (os.open, open, Path.read_text) counts.
"""

from __future__ import annotations

from collections import Counter
import contextlib
import json
import os
from pathlib import Path
import signal
import sys
import threading
import unittest
from unittest.mock import patch

from components.compliance.country_pack import (
    CountryPackError, PackValidationError, load_country_pack, resolve_country_pack,
)
from components.compliance.country_pack import loader
from components.compliance.country_pack.bundle import MAX_FILE_BYTES, read_bundle
from components.compliance.country_pack.certification import bundle_certification_refusals, certification_refusals
from components.compliance.country_pack.tests import test_country_pack_go_live_gate as gate_tests

_opened: list[Path] | None = None  # recording only while a test sets it


def _audit(event: str, args: tuple) -> None:
    if event == "open" and _opened is not None and isinstance(args[0], (str, bytes, os.PathLike)):
        _opened.append(Path(os.fsdecode(args[0])))


sys.addaudithook(_audit)  # audit hooks cannot be removed; it records nothing unless `_opened` is a list


class TestPackBundle(unittest.TestCase):
    def setUp(self) -> None:
        # The go-live gate suite's synthetic certified fixture (module import: its tests do not run twice).
        self.fixture = gate_tests.TestCountryPackGoLiveGate("test_production_accepts_certified_verified_pack")
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.packs_dir = self.fixture.packs_dir

    def _write(self, status: str = "certified", evidence: str = "verified_official") -> str:
        version = self.fixture._write(status, evidence)
        (self._dir(version) / "strings.json").write_text(json.dumps({"greeting": {"ar": "مرحبا", "en": "Hi"}}),
                                                          encoding="utf-8")
        return version

    def _dir(self, version: str) -> Path:
        return self.packs_dir / "sa" / version

    def _opens(self, load) -> Counter:
        """Run `load` and count opens of files under the packs root, by path relative to it."""
        global _opened
        _opened = []
        try:
            load()
        finally:
            opened, _opened = _opened, None
        return Counter(str(p.relative_to(self.packs_dir)) for p in opened if p.is_relative_to(self.packs_dir))

    @contextlib.contextmanager
    def _deadline(self, seconds: int = 10):
        """Fail, never hang, if the body blocks (a FIFO opened for reading). POSIX main thread only.

        The handler raises AssertionError on purpose: a TimeoutError is an OSError, which the reader would
        record as an unreadable file and so hide the hang.
        """
        if not hasattr(signal, "SIGALRM") or threading.current_thread() is not threading.main_thread():
            yield
            return

        def on_alarm(signum, frame):
            self.fail(f"blocked for {seconds} s: a non-regular file was opened for reading")
        previous = signal.signal(signal.SIGALRM, on_alarm)
        signal.alarm(seconds)
        try:
            yield
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, previous)

    def _pad(self, path: Path, size: int) -> None:
        """Pad a JSON file with trailing spaces (still valid JSON) to exactly `size` bytes."""
        data = path.read_bytes()
        path.write_bytes(data + b" " * (size - len(data)))
        self.assertEqual(path.stat().st_size, size)

    def _after_read(self, change):
        """Patch the loader's bundle reader to apply `change` to the files on disk right after the read."""
        def read_then_change(directory, **kwargs):
            bundle = read_bundle(directory, **kwargs)
            change(Path(directory))
            return bundle
        return patch.object(loader, "read_bundle", read_then_change)

    def test_each_pack_file_is_opened_once_per_load(self) -> None:  # CMP39-T24
        v = self._write()
        other = self._write()  # unpinned loads also scan this candidate's pack.json, once
        latest = max(v, other, key=lambda s: tuple(map(int, s.split("."))))
        files = ("pack.json", "manifest.json", "evidence.json", "strings.json")
        for name, load, version in (
            ("pinned load", lambda: load_country_pack("SA", self.packs_dir, version=v), v),
            ("pinned resolve", lambda: resolve_country_pack("SA", self.packs_dir, version=v), v),
            ("unpinned", lambda: load_country_pack("SA", self.packs_dir), latest),
            ("unpinned, test packs", lambda: load_country_pack(
                "SA", self.packs_dir, allow_test_packs=True, environment="sandbox"), latest),
        ):
            with self.subTest(name):
                counts = self._opens(load)
                for filename in files:
                    self.assertEqual(counts[f"sa/{version}/{filename}"], 1, filename)
                self.assertLessEqual(max(counts.values()), 1)

    def test_gate_opens_no_pack_file_after_the_bundle_is_built(self) -> None:  # CMP39-T24
        v = self._write()
        late: list[Path] = []

        def read_then_record(directory, **kwargs):
            global _opened
            bundle = read_bundle(directory, **kwargs)
            _opened = late
            return bundle
        try:
            with patch.object(loader, "read_bundle", read_then_record):
                load_country_pack("SA", self.packs_dir, version=v)
        finally:
            globals()["_opened"] = None
        self.assertEqual([p for p in late if p.is_relative_to(self.packs_dir)], [])

    def test_fixing_a_file_after_the_read_does_not_lift_a_refusal(self) -> None:
        v = self._write("certified", "secondary")
        evidence_path = self._dir(v) / "evidence.json"
        good = evidence_path.read_text(encoding="utf-8")
        record = json.loads(good)
        record["certification"]["accountant"]["name"] = "-"
        evidence_path.write_text(json.dumps(record), encoding="utf-8")
        with self._after_read(lambda d: (d / "evidence.json").write_text(good, encoding="utf-8")):
            with self.assertRaises(PackValidationError) as ctx:
                load_country_pack("SA", self.packs_dir, version=v)
        self.assertIn("secondary evidence requires a named accountant sign-off for this market", ctx.exception.errors)
        load_country_pack("SA", self.packs_dir, version=v)  # the fixed file is accepted on the next read

    def test_breaking_files_after_the_read_does_not_refuse_an_accepted_pack(self) -> None:
        v = self._write()

        def break_files(directory: Path) -> None:
            (directory / "manifest.json").unlink()
            (directory / "evidence.json").write_text("{", encoding="utf-8")
            (directory / "pack.json").write_text("[]", encoding="utf-8")
        with self._after_read(break_files):
            self.assertEqual(load_country_pack("SA", self.packs_dir, version=v)["version"], v)

    def test_bundle_is_immutable_and_each_parse_is_fresh(self) -> None:
        bundle = read_bundle(self._dir(self._write()))
        with self.assertRaises(TypeError):
            bundle.contents["pack.json"] = b"{}"  # type: ignore[index]
        with self.assertRaises(AttributeError):
            bundle.directory = Path("elsewhere")  # type: ignore[misc]
        first = bundle.parse("evidence.json")
        first["certification"] = None
        self.assertIsNotNone(bundle.parse("evidence.json")["certification"])

    def test_missing_companions_refuse_in_production_only(self) -> None:  # CMP39-T25
        for filename in ("manifest.json", "evidence.json"):
            with self.subTest(filename=filename):
                v = self._write()
                (self._dir(v) / filename).unlink()
                with self.assertRaises(PackValidationError) as ctx:
                    load_country_pack("SA", self.packs_dir, version=v)
                self.assertIn(f"{filename}: missing, unreadable or malformed JSON", ctx.exception.errors)
                for env in ("sandbox", "test"):
                    load_country_pack("SA", self.packs_dir, version=v, environment=env)
        # A version with only pack.json (the repo sample) still loads outside production.
        load_country_pack("SA", gate_tests.SAMPLE_PACKS_DIR, version="0.1.0", allow_test_packs=True,
                          environment="test")

    def test_extra_files_are_never_read_and_change_no_verdict(self) -> None:
        # Unchanged from before CMP-041: the directory loader ignores extra files. Refusing them
        # (`file_set_invalid`, ADR-0071 1.1) belongs to the signed store path (CMP-042).
        accepted, refused = self._write(), self._write("reviewed")
        for v in (accepted, refused):
            (self._dir(v) / "extra.json").write_text("{", encoding="utf-8")
            (self._dir(v) / "notes").mkdir()
        counts = self._opens(lambda: load_country_pack("SA", self.packs_dir, version=accepted))
        self.assertEqual(counts[f"sa/{accepted}/extra.json"], 0)
        with self.assertRaises(PackValidationError):
            load_country_pack("SA", self.packs_dir, version=refused)

    def test_symlinked_or_non_regular_files_are_never_read(self) -> None:  # CMP39-T45
        for filename, kind in (("manifest.json", "symlink"), ("evidence.json", "symlink"), ("evidence.json", "fifo")):
            with self.subTest(filename=filename, kind=kind):
                v = self._write()
                path = self._dir(v) / filename
                if kind == "symlink":
                    target = self.packs_dir / f"{v}-{filename}"
                    path.rename(target)  # a valid file, reachable only through the link
                    path.symlink_to(target)
                else:
                    path.unlink()
                    os.mkfifo(path)  # opened without blocking, then refused as not a regular file
                with self._deadline(), self.assertRaises(PackValidationError) as ctx:
                    load_country_pack("SA", self.packs_dir, version=v)
                self.assertIn(f"{filename}: missing, unreadable or malformed JSON", ctx.exception.errors)
                with self._deadline():
                    load_country_pack("SA", self.packs_dir, version=v, environment="sandbox")

    def test_refused_pack_json_raises_a_pack_error(self) -> None:  # CMP39-T45; review finding L2
        v = self._write()
        pack = self._dir(v) / "pack.json"
        pack.rename(self.packs_dir / f"{v}-pack.json")
        pack.symlink_to(self.packs_dir / f"{v}-pack.json")
        for name, load in (
            ("pinned, production", lambda: load_country_pack("SA", self.packs_dir, version=v)),
            ("pinned, sandbox", lambda: load_country_pack("SA", self.packs_dir, version=v, environment="sandbox")),
            ("pinned resolve", lambda: resolve_country_pack("SA", self.packs_dir, version=v)),
            ("unpinned scan", lambda: load_country_pack("SA", self.packs_dir)),
            ("unpinned, test packs", lambda: load_country_pack(
                "SA", self.packs_dir, allow_test_packs=True, environment="sandbox")),
        ):
            with self.subTest(name):
                with self.assertRaises(CountryPackError) as ctx:  # fails closed, as every pack refusal does
                    load()
                self.assertIsInstance(ctx.exception.__cause__, OSError)
                self.assertIn(f"SA@{v}: pack.json could not be read", str(ctx.exception))
        newer = self._write()  # the refused version is now a candidate that would not be chosen
        self.assertGreater(tuple(map(int, newer.split("."))), tuple(map(int, v.split("."))))
        with self.assertRaises(CountryPackError) as ctx:  # the scan's refusal is never swallowed
            load_country_pack("SA", self.packs_dir)
        self.assertIn(f"SA@{v}: pack.json could not be read", str(ctx.exception))
        self.assertEqual(load_country_pack("SA", self.packs_dir, allow_test_packs=True,
                                           environment="sandbox")["version"], newer)  # no scan read: as before

    def test_size_limit_is_one_mib_per_file(self) -> None:  # ADR-0071 1.1; review finding M1
        self.assertEqual(MAX_FILE_BYTES, 1024 * 1024)
        v = self._write()
        self._pad(self._dir(v) / "pack.json", MAX_FILE_BYTES)
        load_country_pack("SA", self.packs_dir, version=v)  # exactly 1 MiB is accepted
        self._pad(self._dir(v) / "pack.json", MAX_FILE_BYTES + 1)
        for env in ("production", "sandbox"):
            with self.subTest(pack_json="1 MiB + 1", environment=env):
                with self.assertRaises(CountryPackError) as ctx:
                    load_country_pack("SA", self.packs_dir, version=v, environment=env)
                self.assertIsInstance(ctx.exception.__cause__, OSError)
                self.assertIn("larger than 1 MiB", str(ctx.exception))
        with self.assertRaises(CountryPackError):  # the unpinned scan is bounded too
            load_country_pack("SA", self.packs_dir)
        for filename, message in (("evidence.json", "evidence.json: missing, unreadable or malformed JSON"),
                                  ("strings.json", "strings.json: unreadable or malformed JSON")):
            with self.subTest(companion=filename):
                v = self._write()
                self._pad(self._dir(v) / filename, MAX_FILE_BYTES)
                load_country_pack("SA", self.packs_dir, version=v)
                self._pad(self._dir(v) / filename, MAX_FILE_BYTES + 1)
                with self.assertRaises(PackValidationError) as ctx:
                    load_country_pack("SA", self.packs_dir, version=v)
                self.assertIn(message, ctx.exception.errors)
                load_country_pack("SA", self.packs_dir, version=v, environment="sandbox")  # unchanged outside production

    def test_strings_json_is_parsed_strictly_in_production(self) -> None:  # CMP39-T45
        for text in ('{"a": "x", "a": "y"}', "{"):
            with self.subTest(text=text):
                v = self._write()
                (self._dir(v) / "strings.json").write_text(text, encoding="utf-8")
                with self.assertRaises(PackValidationError) as ctx:
                    load_country_pack("SA", self.packs_dir, version=v)
                self.assertTrue(any(r.startswith("strings.json: malformed JSON (") for r in ctx.exception.errors))
                load_country_pack("SA", self.packs_dir, version=v, environment="sandbox")
        v = self._write()
        (self._dir(v) / "strings.json").unlink()  # optional: absent is fine
        load_country_pack("SA", self.packs_dir, version=v)

    def test_unreadable_strings_json_refuses_in_production(self) -> None:  # CMP39-T45; review finding L1
        for kind in ("invalid_encoding", "symlink", "directory", "fifo"):
            with self.subTest(kind=kind):
                v = self._write()
                path = self._dir(v) / "strings.json"
                if kind == "invalid_encoding":
                    path.write_bytes(b"\xff")
                elif kind == "symlink":
                    path.rename(self.packs_dir / f"{v}-strings.json")
                    path.symlink_to(self.packs_dir / f"{v}-strings.json")
                elif kind == "directory":
                    path.unlink()
                    path.mkdir()
                else:
                    path.unlink()
                    os.mkfifo(path)
                with self._deadline(), self.assertRaises(PackValidationError) as ctx:
                    load_country_pack("SA", self.packs_dir, version=v)
                self.assertIn("strings.json: unreadable or malformed JSON", ctx.exception.errors)
                with self._deadline():
                    load_country_pack("SA", self.packs_dir, version=v, environment="sandbox")

    def test_directory_entry_point_matches_the_bundle_check(self) -> None:
        v = self._write("certified", "secondary")
        pack = json.loads((self._dir(v) / "pack.json").read_text(encoding="utf-8"))
        pack["packId"] = "other"
        reasons = certification_refusals(pack, self._dir(v))
        self.assertTrue(reasons)
        self.assertEqual(reasons, bundle_certification_refusals(pack, read_bundle(self._dir(v))))


if __name__ == "__main__":
    unittest.main()

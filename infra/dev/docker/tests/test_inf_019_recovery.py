"""INF-019 slice 2: backup and restore of the local foundation, offline (a fake Docker)."""

import io
import json
import os
import signal
from pathlib import Path
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

DOCKER_DIR = Path(__file__).resolve().parents[1]
if str(DOCKER_DIR) not in sys.path:
    sys.path.insert(0, str(DOCKER_DIR))

import foundation as f  # noqa: E402
import foundation_recovery as fb  # noqa: E402

PINS = json.loads((DOCKER_DIR / "engine-pins.json").read_text(encoding="utf-8"))["x-pins"]["apps"]
APPS = {name: pin["version"] for name, pin in PINS.items()}
HEAD = subprocess.run(["git", "-C", str(DOCKER_DIR), "rev-parse", "HEAD"], capture_output=True, text=True,
                      check=True).stdout.strip()
CURRENT = {name: {"version": version, "commit": HEAD} for name, version in APPS.items()}
CURRENT["change_engine"]["uncommitted"] = False
TABLES = {"tabUser": {"rows": 2, "checksum": "11"}, "tabNote": {"rows": 1, "checksum": "22"},
          "tabX_id_seq": {"next": 5}}
SETTINGS = {"db_name": "_old", "db_password": "dummy-old-db", "encryption_key": "dummy-key", "disable_render_safe_exec": 1}
MOUNTED = str((f.REPO / "apps/engine/change_engine").resolve())
RUNNING = {name: {"State": "running", "ID": f"{name}-id"} for name in
           ("mariadb", "redis-cache", "redis-queue", "engine", "worker", "scheduler")}


def a_tar(files):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        directory = tarfile.TarInfo("files")
        directory.type = tarfile.DIRTYPE
        archive.addfile(directory)
        for name, data in files.items():
            info = tarfile.TarInfo(f"files/{name}")
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        patcher = mock.patch.dict(os.environ, {"SESHNA_FOUNDATION_SECRETS_DIR": str(self.tmp / "secrets"),
                                               "SESHNA_FOUNDATION_BACKUP_DIR": str(self.tmp / "backups")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.steps = []
        for target, name, value in ((fb, "current_versions", lambda: json.loads(json.dumps(CURRENT))),
                                    (f, "refuse_if_busy", lambda *a: None)):
            patcher = mock.patch.object(target, name, side_effect=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def fake_compose(self, project, env, *args, **kwargs):
        self.steps.append(" ".join(args))
        return subprocess.CompletedProcess(args, 0, "", "")

    def fake_pipe(self, argv, env, out=None, source=None, timeout=0):
        name = Path(out).name if out else f"load {argv[-1]}"
        self.steps.append(name)
        if out:  # what a hard kill at this moment would leave: nothing that looks finished
            self.visible.extend(p.name for p in Path(out).parents[1].iterdir() if not p.name.startswith("."))
        if self.pipe_error and name == "database.sql":
            if isinstance(self.pipe_error, int):  # a real signal to this process, as `kill` sends it
                os.kill(os.getpid(), self.pipe_error)
            raise self.pipe_error
        content = {"database.sql": b"CREATE TABLE x;\n" + self.dump_end,
                   "public-files.tar": a_tar({"logo.png": b"public bytes"}),
                   "private-files.tar": a_tar({"contract.pdf": b"private bytes"})}.get(name)
        if out:
            with fb.new_file(out) as handle:
                handle.write(content)

    def run_backup(self, rows=RUNNING, settings=SETTINGS, pipe_error=None, dump_end=fb.DUMP_END,
                   encrypted="0", pending=0, mounted=MOUNTED, current=CURRENT, floats=(), restart_error=None,
                   live=None):
        f.load_secrets("proj", create=True)
        self.pipe_error, self.dump_end, self.restarted, self.visible = pipe_error, dump_end, [], []
        probes = {"versions": {"site": "ok", "apps": APPS, "pending": pending}, "site": {"site": "ok"}}
        mounts = json.dumps({"Config": {"Image": "proj-engine"},
                             "Mounts": [{"Destination": "/bench/apps/change_engine", "Source": mounted},
                                        {"Destination": "/bench/sites", "Source": "/var/lib/docker/volumes/x"}]})
        with mock.patch.object(f, "compose", side_effect=self.fake_compose), \
                mock.patch.object(f, "containers", return_value=rows), \
                mock.patch.object(f, "probe", side_effect=lambda p, e, mode, **k: probes[mode]), \
                mock.patch.object(fb, "read_site_config", return_value=dict(settings)), \
                mock.patch.object(fb, "query", side_effect=lambda p, e, db, text: [list(c) for c in floats]
                                  if "COLUMNS" in text else [[encrypted]]), \
                mock.patch.object(fb, "current_versions", return_value=json.loads(json.dumps(current))), \
                mock.patch.object(f, "run", return_value=subprocess.CompletedProcess([], 0, mounts, "")), \
                mock.patch.object(fb, "pipe", side_effect=self.fake_pipe), \
                mock.patch.object(fb, "table_facts", side_effect=lambda *a: self.steps.append("tables") or TABLES), \
                mock.patch.object(fb, "hash_files", side_effect=lambda *a, **k: self.steps.append("hash") or (
                    live if live is not None else self.site_files())), \
                mock.patch.object(fb, "restart", side_effect=lambda p, e, was, t: self.fake_restart(was, restart_error)), \
                redirect_stdout(io.StringIO()):
            fb.backup("proj", 60)
        return self.finished()

    def site_files(self):  # what the fake site volume holds: the same files as the fake archives
        files = {}
        for top, name, data in (("public", "logo.png", b"public bytes"), ("private", "contract.pdf", b"private bytes")):
            path = self.tmp / f"{top}.tar"
            path.write_bytes(a_tar({name: data}))
            files.update(fb.tar_files(path, top))
        return files

    def fake_restart(self, was, error):
        self.restarted.append(was)
        self.during_restart = {sig: signal.getsignal(sig) for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)}
        self.detached = f.DETACHED
        if error:
            raise error

    def finished(self):
        base = self.tmp / "backups" / "proj"
        return sorted(base.iterdir()) if base.exists() else []


class BackupTests(Base):
    def test_a_backup_is_a_complete_private_folder_with_a_manifest(self):
        (folder,) = self.run_backup()
        self.assertFalse(folder.name.startswith("."))
        self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)
        self.assertEqual(sorted(os.listdir(folder)), sorted(fb.NAMES))
        for name in fb.NAMES:
            self.assertEqual(stat.S_IMODE((folder / name).stat().st_mode), 0o600)
        manifest = json.loads((folder / "manifest.json").read_text())
        self.assertEqual(manifest["format"], fb.FORMAT)
        self.assertEqual(manifest["tables"], TABLES)
        self.assertEqual(manifest["apps"]["change_engine"]["commit"], HEAD)
        for name in fb.DATA:
            self.assertEqual(manifest["files"][name], fb.file_facts(folder / name))
        self.assertEqual(set(manifest["site_files"]), {"public/files/logo.png", "private/files/contract.pdf"})
        site = json.loads((folder / "site.json").read_text())
        self.assertEqual(site, {"encryption_key": "dummy-key"})  # only the allow-list; the rest is named
        self.assertEqual(self.restarted, [["worker", "scheduler"]])
        self.assertEqual(self.visible, [])  # while it was written, the folder had a hidden temporary name

    def test_nothing_runs_on_the_site_while_it_is_copied(self):
        self.run_backup()
        stop = self.steps.index("stop engine worker scheduler")
        for step in ("database.sql", "public-files.tar", "private-files.tar", "tables"):
            self.assertLess(stop, self.steps.index(step))

    def test_an_interrupted_or_failed_backup_leaves_no_finished_folder_and_restarts(self):
        for error, rows in ((KeyboardInterrupt(), RUNNING), (f.Failure("dump failed"), RUNNING),
                            (KeyboardInterrupt(), {**RUNNING, "scheduler": {"State": "exited"}})):
            with self.subTest(error=error, rows=len(rows)), self.assertRaises(type(error)):
                self.run_backup(rows=rows, pipe_error=error)
            self.assertEqual(self.finished(), [])
            self.assertEqual(self.restarted, [["worker", "scheduler"] if rows is RUNNING else ["worker"]])

    def test_sigterm_and_sighup_take_the_same_clean_path_as_ctrl_c(self):
        for sig in (signal.SIGTERM, signal.SIGHUP):  # not what an earlier test left behind
            self.addCleanup(signal.signal, sig, signal.signal(sig, signal.SIG_DFL))
        before = {sig: signal.getsignal(sig) for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)}
        for sig in (signal.SIGTERM, signal.SIGHUP):
            with self.subTest(sig=sig), self.assertRaises(KeyboardInterrupt):
                self.run_backup(pipe_error=sig)
            self.assertEqual(self.finished(), [])
            self.assertEqual(self.restarted, [["worker", "scheduler"]])
            self.assertEqual({s: signal.getsignal(s) for s in before}, before)  # old handlers back

    def test_the_restart_cannot_be_interrupted(self):
        """Ignored in Python, and its children run in their own session: a terminal Ctrl-C reaches the whole group."""
        self.run_backup()
        self.assertEqual(set(self.during_restart.values()), {signal.SIG_IGN})
        self.assertIs(self.detached, True)
        self.assertIs(f.DETACHED, False)
        with mock.patch.object(f.subprocess, "run") as run:
            f.run(["docker", "ps"])
            self.assertIs(run.call_args.kwargs["start_new_session"], False)
            f.DETACHED = True
            try:
                f.run(["docker", "ps"])
            finally:
                f.DETACHED = False
            self.assertIs(run.call_args.kwargs["start_new_session"], True)

    def test_a_failed_restart_says_the_stack_is_stopped_and_keeps_the_first_error(self):
        with self.assertRaises(f.Failure) as caught:
            self.run_backup(pipe_error=f.Failure("dump failed"), restart_error=f.Failure("engine did not start"))
        for words in ("engine did not start", "run start", "dump failed"):
            self.assertIn(words, str(caught.exception))
        with self.assertRaisesRegex(f.Failure, "interrupted"):
            self.run_backup(pipe_error=KeyboardInterrupt(), restart_error=f.Failure("engine did not start"))

    def test_site_files_are_hashed_on_the_volume_and_the_archive_must_match(self):
        """A file the copy left out must not end in "all match": the manifest holds the volume's own hashes."""
        self.run_backup()
        self.assertLess(self.steps.index("stop engine worker scheduler"), self.steps.index("hash"))
        __import__("shutil").rmtree(self.finished()[0])
        missing = {"public/files/logo.png": {"sha256": "x", "size": 1}, "private/files/lost.pdf": {"sha256": "y", "size": 2}}
        with self.assertRaisesRegex(f.Failure, "archives differ from the site files"):
            self.run_backup(live=missing)
        self.assertEqual(self.finished(), [])

    def test_unknown_site_settings_are_not_taken_over_and_are_named(self):
        with mock.patch.object(f, "say") as say:
            self.run_backup()
        self.assertIn("disable_render_safe_exec", " ".join(str(c.args[0]) for c in say.call_args_list))

    def test_float_columns_are_refused_before_anything_stops(self):
        """FLOAT loses digits in a dump, so the restore comparison would refuse every copy."""
        with self.assertRaisesRegex(f.Failure, r"tabNote\.weight"):
            self.run_backup(floats=[("tabNote", "weight")])
        self.assertNotIn("stop engine worker scheduler", self.steps)

    def test_a_busy_project_is_not_backed_up(self):
        with mock.patch.object(f, "refuse_if_busy", side_effect=f.Failure("still running")):
            with self.assertRaisesRegex(f.Failure, "still running"):
                self.run_backup()
        self.assertEqual(self.steps, [])

    def test_leftover_temporary_folders_are_removed_at_the_next_backup(self):
        old = fb.private_dir(self.tmp / "backups" / "proj") / ".20200101T000000Z.part"
        old.mkdir(mode=0o700)
        (old / "database.sql").touch()
        with mock.patch.object(f, "say") as say:
            self.assertEqual(len(self.run_backup()), 1)
        self.assertFalse(old.exists())
        self.assertIn(".20200101T000000Z.part", " ".join(str(c.args[0]) for c in say.call_args_list))

    def test_only_an_unfinished_backup_folder_is_ever_removed(self):
        base = fb.private_dir(self.tmp / "backups" / "proj")
        (base / ".notes.part").mkdir()
        (base / ".20200101T000000Z.part").write_text("a file")
        (self.tmp / "elsewhere").mkdir()
        (base / ".20200102T000000Z.part").symlink_to(self.tmp / "elsewhere")
        self.run_backup()
        self.assertEqual({p.name for p in self.finished() if p.name.startswith(".")},
                         {".notes.part", ".20200101T000000Z.part", ".20200102T000000Z.part"})
        self.assertTrue((self.tmp / "elsewhere").is_dir())

    def test_a_dump_without_its_last_line_is_not_a_backup(self):
        with self.assertRaisesRegex(f.Failure, "did not finish"):
            self.run_backup(dump_end=b"INSERT INTO x VALUES (1")
        self.assertEqual(self.finished(), [])

    def test_encrypted_values_without_their_key_are_refused(self):
        with self.assertRaisesRegex(f.Failure, "encryption_key"):
            self.run_backup(settings={"db_name": "_old"}, encrypted="3")
        self.assertEqual(self.finished(), [])
        self.assertEqual(len(self.run_backup(settings={"db_name": "_old"})), 1)  # a new site makes its key at first use

    def test_a_stopped_project_is_not_backed_up(self):
        with self.assertRaisesRegex(f.Failure, "run start first"):
            self.run_backup(rows={**RUNNING, "engine": {"State": "exited"}})
        self.assertNotIn("stop engine worker scheduler", self.steps)

    def test_code_the_database_is_not_updated_for_is_never_started_by_a_backup(self):
        """The backup starts the engine, worker and scheduler again on the mounted code, without a database update."""
        dirty = json.loads(json.dumps(CURRENT))
        dirty["change_engine"]["uncommitted"] = True
        for case, words in (({"pending": 2}, "not applied"), ({"pending": "OperationalError"}, "not applied"),
                            ({"mounted": "/elsewhere/apps/engine/change_engine"}, "another checkout"),
                            ({"current": dirty}, "Commit them first")):
            self.steps = []
            with self.subTest(case=case), self.assertRaisesRegex(f.Failure, words):
                self.run_backup(**case)
            self.assertEqual(self.steps, [])  # refused before anything was stopped
            self.assertEqual(self.finished(), [])

    def test_every_folder_it_creates_is_private(self):
        base = self.tmp / "deep" / "backups" / "proj"
        fb.private_dir(base)
        for level in (self.tmp / "deep", self.tmp / "deep" / "backups", base):
            self.assertEqual(stat.S_IMODE(level.stat().st_mode), 0o700)

    def test_the_backup_folder_must_be_outside_the_repository(self):
        with mock.patch.dict(os.environ, {"SESHNA_FOUNDATION_BACKUP_DIR": str(DOCKER_DIR / "x")}):
            with self.assertRaisesRegex(f.Failure, "outside the repository"):
                fb.backups_dir("proj")

    def test_restart_waits_for_the_engine_before_the_worker(self):
        with mock.patch.object(f, "compose", side_effect=self.fake_compose), \
                mock.patch.object(f, "start_background") as background:
            fb.restart("proj", {}, ["worker"], 60)
        self.assertEqual(self.steps, ["up -d --no-deps engine"])
        self.assertEqual(background.call_args.args[-1], ["worker"])


class RestoreTests(Base):
    def setUp(self):
        super().setUp()
        (self.folder,) = self.run_backup()
        self.steps = []

    def run_restore(self, project="new", tables=TABLES, files=None, fail=None):
        files = files if files is not None else json.loads((self.folder / "manifest.json").read_text())["site_files"]

        def program(p, e, mode, settings=None):
            self.steps.append(mode)
            if mode == fail:
                raise f.Failure(f"{mode} failed")
            return {"restore-prepare": {"db": "_new"}}.get(mode, {})

        def record(name, value=None):
            return lambda *a, **k: self.steps.append(name) or value

        self.dump_end, self.pipe_error = b"", None
        with mock.patch.object(f, "compose", side_effect=self.fake_compose), \
                mock.patch.object(f, "has_volumes", return_value=False), \
                mock.patch.object(f, "engine_up", side_effect=record("engine up")), \
                mock.patch.object(f, "probe", return_value={"site": "missing"}), \
                mock.patch.object(fb, "engine_program", side_effect=program), \
                mock.patch.object(fb, "pipe", side_effect=self.fake_pipe), \
                mock.patch.object(fb, "table_facts", side_effect=record("tables", tables)), \
                mock.patch.object(fb, "hash_files", side_effect=record("restore-files", files)), \
                mock.patch.object(f, "migrate", side_effect=record("migrate")), \
                mock.patch.object(f, "run_background", side_effect=record("worker and scheduler")), \
                redirect_stdout(io.StringIO()):
            fb.restore(str(self.folder), project, 60)

    def test_order_compare_before_any_update_or_background_work(self):
        self.run_restore()
        order = [self.steps.index(s) for s in ("engine up", "restore-prepare", "load _new", "tables", "restore-files",
                                               "restore-admin", "migrate", "worker and scheduler")]
        self.assertEqual(order, sorted(order))
        self.assertFalse(f.restore_marker("new").exists())
        self.assertTrue(f.secrets_path("new").exists())

    def test_a_mismatch_stops_before_any_update_and_the_copy_stays_unusable(self):
        changed = {**TABLES, "tabNote": {"rows": 0, "checksum": "22"}}
        for tables, files in ((changed, None), (TABLES, {})):
            project = f"bad{len(self.steps)}"
            self.steps = []
            with self.subTest(tables=tables is changed), self.assertRaisesRegex(f.Failure, "must not be used"):
                self.run_restore(project, tables=tables, files=files)
            self.assertFalse({"restore-admin", "migrate", "worker and scheduler"} & set(self.steps))
            self.assertTrue(f.restore_marker(project).exists())
            with self.assertRaisesRegex(f.Failure, "did not pass its comparison"):
                f.start(project, 60)

    def test_until_the_copy_has_its_own_password_it_must_not_be_used(self):
        for step in ("restore-prepare", "restore-admin"):
            project = f"stop-{step}"
            with self.subTest(step=step), self.assertRaisesRegex(f.Failure, "this copy must not be used"):
                self.run_restore(project, fail=step)
            self.assertNotIn("migrate", self.steps)
            self.assertTrue(f.restore_marker(project).exists())
            with self.assertRaisesRegex(f.Failure, "did not finish or did not pass"):
                f.start(project, 60)
            with self.assertRaisesRegex(f.Failure, "did not finish or did not pass"):
                fb.backup(project, 60)

    def test_restore_checks_the_app_versions_before_anything_is_created(self):
        with mock.patch.object(fb, "refuse_newer_apps", side_effect=f.Failure("newer")), \
                mock.patch.object(f, "compose") as compose, self.assertRaisesRegex(f.Failure, "newer"):
            fb.restore(str(self.folder), "new", 60)
        compose.assert_not_called()
        self.assertFalse(f.restore_marker("new").exists())

    def test_site_settings_with_a_database_password_or_no_tables_are_refused(self):
        def resign(d, name):  # change a file and its manifest entry together, as a careless editor would
            data = json.loads((d / "manifest.json").read_text())
            if name:
                data["files"][name] = fb.file_facts(d / name)
            return data

        def password(d):
            (d / "site.json").write_text(json.dumps({"encryption_key": "k", "db_password": "dummy"}))
            (d / "manifest.json").write_text(json.dumps(resign(d, "site.json")))

        def no_tables(d):
            data = resign(d, None)
            data["tables"] = {}
            (d / "manifest.json").write_text(json.dumps(data))

        def extra_key(d):
            (d / "site.json").write_text(json.dumps({"encryption_key": "k", "disable_render_safe_exec": 1}))
            (d / "manifest.json").write_text(json.dumps(resign(d, "site.json")))

        def not_json(d):
            (d / "site.json").write_text("{not json")
            (d / "manifest.json").write_text(json.dumps(resign(d, "site.json")))

        def a_text(d):
            (d / "site.json").write_text(json.dumps("dummy-value"))
            (d / "manifest.json").write_text(json.dumps(resign(d, "site.json")))

        def bad_apps(d):
            data = resign(d, None)
            data["apps"] = {"frappe": "15.0.0"}
            (d / "manifest.json").write_text(json.dumps(data))

        def archive(d):  # a file dropped from the archive, its hash written again: the site-file list still differs
            (d / "public-files.tar").write_bytes(a_tar({}))
            (d / "manifest.json").write_text(json.dumps(resign(d, "public-files.tar")))

        def open_folder(d):
            os.chmod(d, 0o755)

        for change, words in ((password, "settings"), (no_tables, "lists no tables"), (extra_key, "disable_render"),
                              (not_json, "site.json cannot be read"), (a_text, r"settings\): str$"), (bad_apps, "cannot be read"),
                              (archive, "archives differ"), (open_folder, "group or others")):
            broken = self.tampered(change)
            with self.subTest(change=change.__name__), self.assertRaisesRegex(f.Failure, words):
                fb.verify_backup(broken)
            __import__("shutil").rmtree(broken)

    def tampered(self, change):
        broken = self.tmp / "broken"
        __import__("shutil").copytree(self.folder, broken)
        os.chmod(broken, 0o700)
        change(broken)
        return broken

    def test_a_damaged_backup_is_refused_before_anything_is_created(self):
        def append(name, data=b"x"):
            return lambda d: (d / name).open("ab").write(data)

        def cut(d):
            os.truncate(d / "database.sql", 10)

        def symlink(d):
            (d / "site.json").unlink()
            (d / "site.json").symlink_to(self.folder / "site.json")

        def manifest(change):
            def edit(d):
                data = json.loads((d / "manifest.json").read_text())
                change(data)
                (d / "manifest.json").write_text(json.dumps(data))
            return edit

        def opened(d):
            os.chmod(d / "database.sql", 0o644)

        cases = {"missing": lambda d: (d / "private-files.tar").unlink(), "extra": lambda d: (d / "notes.txt").touch(),
                 "changed": append("public-files.tar"), "truncated": cut, "symlink": symlink, "open": opened,
                 "format": manifest(lambda m: m.update(format=2)), "manifest": append("manifest.json", b"}")}
        for name, change in cases.items():
            broken = self.tampered(change)
            with self.subTest(case=name), mock.patch.object(f, "compose") as compose, \
                    self.assertRaises(f.Failure), redirect_stdout(io.StringIO()):
                fb.restore(str(broken), "new", 60)
            compose.assert_not_called()
            self.assertFalse(f.secrets_path("new").exists())
            self.assertFalse(f.restore_marker("new").exists())
            __import__("shutil").rmtree(broken)
        link = self.tmp / "link"
        link.symlink_to(self.folder)
        with self.assertRaisesRegex(f.Failure, "symbolic link"), redirect_stdout(io.StringIO()):
            fb.restore(str(link), "new", 60)

    def test_a_used_project_is_refused(self):
        for used in ("secrets", "marker", "volumes"):
            project = f"used-{used}"
            if used == "secrets":
                f.load_secrets(project, create=True)
            if used == "marker":
                f.restore_marker(project).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                f.restore_marker(project).touch()
            with self.subTest(used=used), mock.patch.object(f, "has_volumes", return_value=used == "volumes"), \
                    mock.patch.object(f, "engine_up") as up, redirect_stdout(io.StringIO()), \
                    self.assertRaisesRegex(f.Failure, "new project"):
                fb.restore(str(self.folder), project, 60)
            up.assert_not_called()

    def test_a_backup_of_newer_apps_is_refused(self):
        def newer(m):
            m["apps"]["erpnext"]["version"] = "15.200.0"  # newer as a number, older as a string

        def unknown(m):
            m["apps"]["other"] = {"version": "1.0.0"}

        def dirty(m):
            m["apps"]["change_engine"]["uncommitted"] = True

        for change in (newer, unknown, dirty):
            data = json.loads((self.folder / "manifest.json").read_text())
            change(data)
            with self.subTest(change=change.__name__), self.assertRaisesRegex(f.Failure, "the code that made it"):
                fb.refuse_newer_apps(data["apps"])
        apps = json.loads((self.folder / "manifest.json").read_text())["apps"]
        with mock.patch.object(f, "run", return_value=subprocess.CompletedProcess([], 1, "", "")):
            with self.assertRaisesRegex(f.Failure, "not an ancestor"):
                fb.refuse_newer_apps(apps)
        with mock.patch.object(f, "run", return_value=subprocess.CompletedProcess([], 0, "", "")):
            fb.refuse_newer_apps(apps)

    def test_site_settings_reach_the_engine_by_stdin_only(self):
        with mock.patch.object(f, "compose") as compose:
            compose.return_value = subprocess.CompletedProcess([], 0, 'RESTORE {"db": "_n"}\n', "")
            self.assertEqual(fb.engine_program("p", {}, "restore-prepare", {"encryption_key": "dummy-key"}),
                             {"db": "_n"})
        self.assertIn("dummy-key", compose.call_args.kwargs["stdin"])
        self.assertFalse([a for a in compose.call_args.args if "dummy-key" in str(a)])
        compile(compose.call_args.kwargs["stdin"], "restore", "exec")


class PartsTests(Base):
    def test_table_facts_reads_rows_checksums_and_sequences(self):
        answers = iter([[["tabUser", "BASE TABLE"], ["s_seq", "SEQUENCE"]], [],
                        [["rows", "tabUser", "2"], ["next", "s_seq", "7"], ["_db.tabUser", "99"]]])
        with mock.patch.object(fb, "query", side_effect=lambda *a: next(answers)) as query:
            self.assertEqual(fb.table_facts("p", {}, "_db"),
                             {"tabUser": {"rows": 2, "checksum": "99"}, "s_seq": {"next": 7}})
        self.assertIn("CHECKSUM TABLE `tabUser` EXTENDED", query.call_args.args[-1])

    def test_objects_the_comparison_does_not_cover_are_refused(self):
        for kinds, others in (([["v", "VIEW"]], []), ([["t", "BASE TABLE"]], [["trigger", "t_bi"]])):
            answers = iter([kinds, others])
            with self.subTest(kinds=kinds), mock.patch.object(fb, "query", side_effect=lambda *a: next(answers)):
                with self.assertRaisesRegex(f.Failure, "does not cover"):
                    fb.table_facts("p", {}, "_db")

    def test_archive_entries_other_than_plain_files_are_refused(self):
        for name, kind in (("files/../../x", tarfile.REGTYPE), ("files/link", tarfile.SYMTYPE),
                           ("other/x", tarfile.REGTYPE), ("/files/x", tarfile.REGTYPE)):
            path = self.tmp / "bad.tar"
            with tarfile.open(path, "w") as archive:
                info = tarfile.TarInfo(name)
                info.type = kind
                archive.addfile(info, io.BytesIO(b""))
            with self.subTest(name=name), self.assertRaisesRegex(f.Failure, "not allowed"):
                fb.tar_files(path, "public")

    def test_an_archive_that_is_not_a_tar_is_refused_plainly(self):
        path = self.tmp / "bad.tar"
        good = a_tar({"x": b"data" * 1000})
        for name, data in (("text", b"not a tar" * 200), ("empty", b""), ("cut inside a file", good[:3000])):
            path.write_bytes(data)
            with self.subTest(name), self.assertRaisesRegex(f.Failure, "bad.tar is not a complete tar archive"):
                fb.tar_files(path, "public")

    def test_pipe_fails_on_an_error_or_a_timeout_and_keeps_only_the_tail_of_its_errors(self):
        noisy = [sys.executable, "-c", "import sys; sys.stderr.write('x' * 3_000_000 + 'LAST WORDS'); sys.exit(3)"]
        with mock.patch.object(fb.subprocess, "run", wraps=subprocess.run) as run, \
                self.assertRaises(f.Failure) as caught:
            fb.pipe(noisy, os.environ)
        self.assertIn("LAST WORDS", str(caught.exception))
        self.assertLess(len(str(caught.exception)), 2000)
        self.assertNotEqual(run.call_args.kwargs["stderr"], subprocess.PIPE)  # never held in memory
        with self.assertRaisesRegex(f.Failure, "did not finish within"):
            fb.pipe([sys.executable, "-c", "import time; time.sleep(5)"], os.environ, timeout=0.5)
        fb.pipe([sys.executable, "-c", "pass"], os.environ)

    def test_dump_and_load_are_safe_and_fit_any_row(self):
        """The load runs no client commands from the file (\\! would run a shell); one packet size everywhere."""
        self.assertIn("--binary-mode", fb.LOAD_SH)
        self.assertIn("--sandbox", fb.LOAD_SH)
        self.assertIn("--skip-comments", fb.DUMP_SH)  # the old database name sits in the dump's comments
        local = (DOCKER_DIR / "docker-compose.local.yml").read_text(encoding="utf-8")
        for text in (fb.LOAD_SH, fb.DUMP_SH, local):
            self.assertIn(f"--max-allowed-packet={fb.PACKET}", text)

    def test_commands_need_and_refuse_the_right_flags(self):
        for argv in (["restore", "--project", "p"], ["backup", "--from", "x"]):
            with self.subTest(argv=argv), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                f.main(argv)

    def test_an_interrupted_backup_or_restore_says_what_was_left(self):
        f.load_secrets("proj", create=True)
        with mock.patch.object(fb, "backup", side_effect=KeyboardInterrupt), redirect_stderr(io.StringIO()) as err:
            self.assertEqual(f.main(["backup", "--project", "proj"]), 130)
        self.assertIn("removes its unfinished folder", err.getvalue())
        self.assertIn("may be complete", err.getvalue())
        with mock.patch.object(fb, "restore", side_effect=KeyboardInterrupt), redirect_stderr(io.StringIO()) as err:
            self.assertEqual(f.main(["restore", "--from", "x", "--project", "new"]), 130)
        self.assertIn("must not be used", err.getvalue())

    def test_run_as_a_script_errors_stay_plain(self):
        """foundation_recovery raises foundation.Failure: the script must catch it, not show a traceback."""
        result = subprocess.run([sys.executable, str(DOCKER_DIR / "foundation.py"), "backup", "--project", "none"],
                                capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("ERROR: Project none has no secret file", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_no_command_deletes_a_volume(self):
        text = (DOCKER_DIR / "foundation_recovery.py").read_text(encoding="utf-8")
        self.assertNotRegex(text, r"\"(down|prune|rm)\"|volume rm|--volumes")


if __name__ == "__main__":
    unittest.main()

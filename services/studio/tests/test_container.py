"""WEB-062: checks of the online demo's container file. Docker is never started here."""
import posixpath
import re
import shutil
import subprocess
import sys

from services.studio import _paths as P

HERE = P.REPO / "services" / "studio"
FILE = (HERE / "Dockerfile").read_text(encoding="utf-8")
STEPS = [re.sub(r"\s+", " ", x) for x in re.sub(r"\\\n", " ", FILE).splitlines() if x and not x.startswith("#")]


def test_every_base_image_is_pinned_by_digest():
    froms = [s for s in STEPS if s.startswith("FROM")]
    assert len(froms) == 2 and all(re.search(r":[\w.-]+@sha256:[0-9a-f]{64}( AS \w+)?$", s) for s in froms)


def test_the_build_fetches_no_program_of_its_own():
    """L4: a `syntax` line makes the build fetch its reader of this file by a name that can move."""
    assert not re.search(r"^#\s*syntax\s*=", FILE, re.M | re.I)


def test_every_copied_path_is_in_the_repo_and_the_engine_is_not():
    paths = [s.split()[1] for s in STEPS if s.startswith("COPY") and "--from" not in s]
    assert paths and all((P.REPO / p).exists() for p in paths)
    assert not any(p.startswith(("apps", ".")) for p in paths)


def test_it_runs_one_worker_without_root_and_names_no_secret():
    assert STEPS.index("USER demo") < next(i for i, s in enumerate(STEPS) if s.startswith("CMD"))
    assert "--workers 1 " in STEPS[-1] and "create_app()" in STEPS[-1]
    assert "--timeout 120 " in STEPS[-1]  # the start works for seconds before the first visitor, on a slow host for many
    assert not re.search(r"DEMO_(PASSCODE|SECRET|ALERT_URL)|API_KEY", FILE)
    ignored = (HERE / "Dockerfile.dockerignore").read_text(encoding="utf-8").splitlines()
    assert ignored[1] == "**" and {"**/.env", "**/.env.*", "**/*.sqlite*"} <= set(ignored)


def test_every_package_has_one_exact_version_and_the_hashes_of_its_files():
    text = (HERE / "requirements-online.txt").read_text(encoding="utf-8").replace("\\\n", " ")
    lines = [x for x in text.splitlines() if x and x[0] != "#"]
    assert lines and all(re.fullmatch(r"[A-Za-z0-9_.-]+==[0-9][0-9.]*( +--hash=sha256:[0-9a-f]{64})+ *", x) for x in lines)
    assert any("--require-hashes" in s and "requirements-online.txt" in s for s in STEPS)
    ai = (HERE / "requirements-ai.txt").read_text(encoding="utf-8")
    assert next(x for x in lines if x.startswith("anthropic==")).split()[0] in ai


def test_the_list_of_packages_is_made_from_a_list_of_what_we_need():
    """L6: who renews the one with the hashes needs to know what it was made from, and gets the versions the rest of the repo has."""
    pinned = (HERE / "requirements-online.txt").read_text(encoding="utf-8")
    wanted = [x for x in (HERE / "requirements-online.in").read_text(encoding="utf-8").splitlines() if x and x[0] != "#"]
    versions = dict(re.findall(r"^([\w.-]+)==([\w.]+) ", pinned, re.M))
    assert len(wanted) == 6 and all(x.partition("==")[2] in ("", versions[re.split("[=>]", x)[0]]) for x in wanted)
    elsewhere = "".join((P.REPO / f).read_text(encoding="utf-8") for f in (
        "services/blueprint/requirements.txt", "services/studio/requirements-ai.txt", "services/discovery/requirements.txt", ".github/workflows/tests.yml"))
    assert all(re.search(rf"\b{re.escape(x)}(?![\w.])", elsewhere) for x in wanted)


def test_a_build_that_does_not_read_the_ignore_file_stops(tmp_path):
    """L3: only BuildKit reads Dockerfile.dockerignore. An older builder would take the tests, and whatever lies in the folder, into the image."""
    step = next(s for s in STEPS if s.startswith("RUN extra="))
    last_copy = max(i for i, s in enumerate(STEPS) if s.startswith("COPY") and "--from" not in s)
    assert STEPS.index(step) > last_copy

    def build(*files):
        for f in files:
            (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / f).write_text("")
        return subprocess.run(["sh", "-c", step.removeprefix("RUN ").replace("/app", str(tmp_path))], capture_output=True, text=True, timeout=20)
    kept = [f for f in container_files() if "/tests/" in f]
    assert kept and build("services/studio/online.py", *kept).returncode == 0  # the one helper that belongs there
    stopped = build("components/compliance/tests/test_a.py")
    assert stopped.returncode != 0 and "BuildKit" in stopped.stdout


def test_github_runs_the_tests_with_the_images_server_and_ai_library():
    """Without them the tests that need them would be skipped, and nobody would see it."""
    jobs = (P.REPO / ".github/workflows/tests.yml").read_text(encoding="utf-8")
    line = re.search(r"Install dependencies \(services/studio\)\n.*\n +run: (pip install .*)", jobs)[1]
    pinned = (HERE / "requirements-online.txt").read_text(encoding="utf-8")
    assert "-r services/studio/requirements-ai.txt" in line and re.search(rf"^{re.escape(re.search(r'gunicorn==[0-9.]+', line)[0])} ", pinned, re.M)


def _matches(pattern: str, path: str) -> bool:
    """One line of the ignore file, the way Docker reads it: `*` stays inside a folder, `**` does not, a folder is all in it."""
    words = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*"}
    rule = "".join(words.get(x, re.escape(x)) for x in re.split(r"(\*\*/|\*\*|\*)", pattern.strip("/")))
    return re.fullmatch(rule + "(/.*)?", path) is not None


def let_in(paths) -> list:
    """Those of these files that the ignore file lets into the build."""
    rules, found = [x for x in (HERE / "Dockerfile.dockerignore").read_text(encoding="utf-8").splitlines() if x and x[0] != "#"], []
    for path in paths:
        out = False
        for rule in rules:  # the last line that names the file decides
            if _matches(rule.lstrip("!"), path):
                out = rule[0] != "!"
        if not out:
            found.append(path)
    return found


def container_files() -> list:
    """The repo's own files the running image gets: its COPY lines, without what the ignore file leaves out."""
    last = max(i for i, s in enumerate(STEPS) if s.startswith("FROM"))
    copied = [s.split()[1] for s in STEPS[last:] if s.startswith("COPY") and "--from" not in s]
    return let_in(f.relative_to(P.REPO).as_posix() for c in copied for f in ([P.REPO / c] if (P.REPO / c).is_file() else (P.REPO / c).rglob("*")) if f.is_file())


def test_no_screen_file_in_the_build_needs_one_that_is_left_out():
    """The build checks the types of every file it gets, so one that imports a test would stop it."""
    listed = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "web"], cwd=P.REPO, capture_output=True, text=True, check=True)
    every = set(listed.stdout.splitlines())
    built = set(let_in(sorted(every)))
    assert "web/app/src/ui/axe.test.tsx" in every - built and "web/app/src/components/practice/AskPanel.tsx" in built
    missing = []
    for file in sorted(f for f in built if f.endswith((".ts", ".tsx")) and (P.REPO / f).is_file()):
        for name in re.findall(r"""(?:from|import)\s*\(?\s*['"](\.{1,2}/[^'"]+)['"]""", (P.REPO / file).read_text(encoding="utf-8")):
            path = posixpath.normpath(posixpath.join(posixpath.dirname(file), name))
            meant = {path + end for end in ("", ".ts", ".tsx", "/index.ts", "/index.tsx")} & every
            if meant and not meant & built:
                missing.append(f"{file} -> {name}")
    assert not missing


JUDGE = """
import pathlib, sys
sys.path[:0] = [sys.argv[1]]
sys.path.append(sys.argv[2])
import test_online as T
import traceback
from services.studio import online
online.log = lambda event, **more: traceback.print_exc() if event == "error" else None  # the test shows what is missing
assert online.__file__.startswith(sys.argv[1])
page = pathlib.Path("out/demo/index.html")
page.parent.mkdir(parents=True)
page.write_text("x")
b = T.Browser(online.App(origin=T.ORIGIN, passcode=T.PASS, secret=T.HOST_KEY, end_day=T.END, store=T.Store("db", T.Limits()),
                         static=pathlib.Path("out").resolve(), send=T.Provider())).sign_in()
b.to_plan()
assert b.approve().status == 200
seen = b.call("GET", "/v1/demo/practice").json
held = seen["held"]
assert b.call("POST", "/v1/demo/practice/release", {"ids": [h["id"] for h in held], "planDigest": seen["planDigest"]}).json == {"approved": len(held), "waiting": 0}
assert all(b.call("GET", f"/v1/demo/{part}").status == 200 for part in ("records", "figures"))
"""


def test_the_judges_whole_path_runs_on_the_containers_files_alone(tmp_path):
    """A file the service reads and the image does not hold shows up here, not in front of a judge."""
    app = tmp_path.resolve() / "app"
    files = container_files()
    assert not [f for f in files if "/tests/" in f and not f.endswith("/identity/mfa_helpers.py")]
    for f in files:
        (app / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(P.REPO / f, app / f)
    ran = subprocess.run([sys.executable, "-B", "-c", JUDGE, str(app), str(HERE / "tests")], cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert ran.returncode == 0, ran.stderr[-2000:]

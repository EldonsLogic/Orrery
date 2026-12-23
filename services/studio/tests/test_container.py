"""WEB-062: static checks of the online demo's container file. Docker is never started here."""
import re

from services.studio import _paths as P

HERE = P.REPO / "services" / "studio"
FILE = (HERE / "Dockerfile").read_text(encoding="utf-8")
STEPS = [re.sub(r"\s+", " ", x) for x in re.sub(r"\\\n", " ", FILE).splitlines() if x and not x.startswith("#")]


def test_every_base_image_is_pinned_by_digest():
    froms = [s for s in STEPS if s.startswith("FROM")]
    assert len(froms) == 2 and all(re.search(r":[\w.-]+@sha256:[0-9a-f]{64}( AS \w+)?$", s) for s in froms)


def test_every_copied_path_is_in_the_repo_and_the_engine_is_not():
    paths = [s.split()[1] for s in STEPS if s.startswith("COPY") and "--from" not in s]
    assert paths and all((P.REPO / p).exists() for p in paths)
    assert not any(p.startswith(("apps", ".")) for p in paths)


def test_it_runs_one_worker_without_root_and_names_no_secret():
    assert STEPS.index("USER demo") < next(i for i, s in enumerate(STEPS) if s.startswith("CMD"))
    assert "--workers 1 " in STEPS[-1] and "create_app()" in STEPS[-1]
    assert not re.search(r"DEMO_(PASSCODE|SECRET|ALERT_URL)|API_KEY", FILE)
    ignored = (HERE / "Dockerfile.dockerignore").read_text(encoding="utf-8").splitlines()
    assert ignored[1] == "**" and {"**/.env", "**/.env.*", "**/*.sqlite*"} <= set(ignored)


def test_every_package_has_one_exact_version():
    lines = [x for x in (HERE / "requirements-online.txt").read_text(encoding="utf-8").splitlines() if x and x[0] != "#"]
    assert lines and all(re.fullmatch(r"[A-Za-z0-9_.-]+==[0-9][0-9.]*", x) for x in lines)
    ai = (HERE / "requirements-ai.txt").read_text(encoding="utf-8")
    assert next(x for x in lines if x.startswith("anthropic==")) in ai

#!/usr/bin/env python3
"""Reviewer gate for component manifests (ADR-0034, GOV-055).

For every components/**/manifest.json, every registry fixture in
services/blueprint/fixtures/registry/*.json and every library manifest in
services/blueprint/library/**/*.json (BPL-073; same manifest shape: owner.github and
certification.level/reviewedBy at the top level), that claims a reviewed level (certification.level is
reviewed, certified or regulated) the check fails when:
  - certification.reviewedBy has no usable GitHub login, or
  - owner.github appears in certification.reviewedBy (an author never reviews their own component).
Logins compare case-insensitively with a leading "@" and surrounding whitespace removed, and
must match the GitHub login charset ([A-Za-z0-9-]{1,39}); any other login fails closed.
A manifest that cannot be read, is not an object, or lacks a valid certification.level or
owner.github also fails (fail closed). Unreviewed levels (draft, tested) are not checked further.
A missing components/, fixtures or library folder fails closed (PR #631 partner review L1).

Personal data (ADR-0065 item 5, BPL-017), for components/ and the library: `dataHandling.storesPersonalData` is only
taken away from true (or from "not said") in the pull request that moves the component to a reviewed level, where the
reviewer rule above applies. An AI draft (`origin.source` component_factory) says true until then. `--base <commit>`
gives the commit to compare with; CI passes the base of the pull request. Without it only the state is checked.
A new draft or tested component that does not say `origin.source` library or upstream_open_source counts as an AI draft.
Not seen: a person who writes a false origin.

Not covered (waits on Q-297): engine-side eligibility or certification binding on compiled artifacts.

Run: python3 scripts/check_component_reviewers.py [--base origin/main]   (standard library only; exit 1 on any problem)
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REVIEWED_LEVELS = {"reviewed", "certified", "regulated"}
UNREVIEWED_LEVELS = {"draft", "tested"}
# GitHub login charset (contracts/component.manifest.schema.json): anything else fails closed, so
# zero-width characters and Unicode lookalikes cannot hide the owner among the reviewers.
LOGIN_RE = re.compile(r"[A-Za-z0-9-]{1,39}")
FIXTURES_DIR = "services/blueprint/fixtures/registry"
LIBRARY_DIR = "services/blueprint/library"


def norm(login):
    return login.strip().lstrip("@").strip().casefold()


def valid_login(login):
    return LOGIN_RE.fullmatch(norm(login)) is not None


def check_manifest(data, label):
    """Return a list of problem strings (empty when the manifest is fine)."""
    if not isinstance(data, dict):
        return [f"{label}: manifest is not a JSON object"]
    cert = data.get("certification")
    if not isinstance(cert, dict):
        return [f"{label}: certification is missing or not an object"]
    level = cert.get("level")
    if not isinstance(level, str):
        return [f"{label}: certification.level {level!r} is missing or not a string"]
    if level in UNREVIEWED_LEVELS:
        return []
    if level not in REVIEWED_LEVELS:
        return [f"{label}: certification.level {level!r} is missing or unknown"]
    owner = data.get("owner")
    owner_login = owner.get("github") if isinstance(owner, dict) else None
    if not isinstance(owner_login, str) or not norm(owner_login):
        return [f"{label}: owner.github is missing or not a string"]
    if not valid_login(owner_login):
        return [f"{label}: owner.github {owner_login!r} is not a valid GitHub login"]
    raw = cert.get("reviewedBy", [])
    if not isinstance(raw, list) or not all(isinstance(x, str) for x in raw):
        return [f"{label}: certification.reviewedBy must be a list of GitHub logins"]
    problems = [f"{label}: certification.reviewedBy entry {x!r} is not a valid GitHub login"
                for x in raw if norm(x) and not valid_login(x)]
    reviewers = {norm(x) for x in raw if valid_login(x)}
    if not reviewers:
        problems.append(f"{label}: level '{level}' needs at least one login in certification.reviewedBy (ADR-0034)")
    if norm(owner_login) in reviewers:
        problems.append(f"{label}: owner.github '{owner_login}' is listed in certification.reviewedBy; "
                        "the owner cannot review their own component (ADR-0034)")
    return problems


def _part(data, key):
    """That part of a manifest, or an empty one when it has the wrong shape (`check_manifest` and the registry refuse that)."""
    return data[key] if isinstance(data.get(key), dict) else {}


def says_personal_data(data):
    """2 when the manifest says it stores personal data, 1 when it does not say, 0 when it says it does not."""
    value = _part(data, "dataHandling").get("storesPersonalData")
    return 2 if value is True else 0 if value is False else 1


def level_of(data):
    level = _part(data, "certification").get("level")
    return level if isinstance(level, str) else None


def check_personal_data(data, label, base):
    """`base` is [(path, manifest)] of the commit to compare with, or None. Return a list of problem strings (ADR-0065 item 5)."""
    level, says, source = level_of(data), says_personal_data(data), _part(data, "origin").get("source")
    # its own file first: two versions of one component may differ, and that is no change in a later pull request
    before = [(path, old) for path, old in base or []
              if path == label and (old.get("id"), old.get("version")) == (data.get("id"), data.get("version"))]
    before = before or [(path, old) for path, old in base or [] if path == label or old.get("id") == data.get("id")]
    if base is not None and not before and level in UNREVIEWED_LEVELS and says < 2 \
            and source not in ("component_factory", "library", "upstream_open_source"):
        return [f"{label}: this new component does not say where it comes from, so it counts as drafted by an AI. Set "
                "origin.source to 'library' if people wrote it, or dataHandling.storesPersonalData to true (ADR-0065)"]
    if level in UNREVIEWED_LEVELS and says < 2 and source == "component_factory":
        return [f"{label}: this AI draft must say dataHandling.storesPersonalData true until a person has read every field. "
                "Only the pull request that moves it to 'reviewed', with the reviewer in certification.reviewedBy, may set "
                "it to false (ADR-0065)"]
    if says >= max((says_personal_data(old) for _, old in before), default=0):
        return []
    was_reviewed = any(level_of(old) in REVIEWED_LEVELS for path, old in before
                       if path == label or old.get("version") == data.get("version"))
    if level in REVIEWED_LEVELS and not was_reviewed:
        return []
    return [f"{label}: dataHandling.storesPersonalData may only stop being true in the pull request that moves the component "
            "to 'reviewed', with the reviewer in certification.reviewedBy. Set it back to true, or have the component "
            "reviewed in this pull request; one that is reviewed already goes back to 'tested' first (ADR-0065)"]


def manifests_at(root, commit):
    """[(path, manifest)] of components/ and the library at `commit`. Raises on anything that cannot be read."""
    def git(*args):
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=True).stdout.decode("utf-8")
    names = git("ls-tree", "-r", "-z", "--name-only", f"{commit}^{{commit}}", "--", "components", LIBRARY_DIR).split("\0")
    wanted = [n for n in names if n.endswith("/manifest.json") or (n.startswith(LIBRARY_DIR) and n.endswith(".json"))]
    found = [(n, json.loads(git("show", f"{commit}:{n}"), parse_constant=_reject_constant)) for n in wanted]
    if not all(isinstance(m, dict) for _, m in found):
        raise ValueError("a manifest is not an object")
    return found


def _reject_constant(name):
    """Strict JSON: NaN, Infinity and -Infinity are not JSON, so the file is malformed."""
    raise ValueError(f"non-standard JSON constant {name}")


def run(root=ROOT, base=None):
    root = Path(root)
    if not (root / "components").is_dir():
        print("FAILED: no components/ folder found; nothing to check (fail closed).")
        return 1
    if not (root / FIXTURES_DIR).is_dir():
        print(f"FAILED: no {FIXTURES_DIR}/ folder found; nothing to check (fail closed).")
        return 1
    if not (root / LIBRARY_DIR).is_dir():
        print(f"FAILED: no {LIBRARY_DIR}/ folder found; nothing to check (fail closed).")
        return 1
    manifests = sorted((root / "components").glob("**/manifest.json"))
    fixtures = sorted((root / FIXTURES_DIR).glob("*.json"))
    library = sorted((root / LIBRARY_DIR).glob("**/*.json"))
    try:
        before = manifests_at(root, base) if base is not None else None
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"FAILED: cannot read the manifests at {base!r} to compare with ({type(exc).__name__}; fail closed).")
        return 1
    problems = []
    for path in manifests + fixtures + library:
        label = path.relative_to(root).as_posix()
        try:
            data = json.loads(path.read_text(encoding="utf-8"), parse_constant=_reject_constant)
        except (OSError, ValueError) as exc:
            problems.append(f"{label}: cannot read manifest ({type(exc).__name__})")
            continue
        problems.extend(check_manifest(data, label))
        if isinstance(data, dict) and path not in fixtures:
            problems.extend(check_personal_data(data, label, before))
    for line in problems:
        print(line)
    if problems:
        print(f"FAILED: {len(problems)} problem(s) in {len(manifests)} manifest(s) "
              f"and {len(fixtures)} registry fixture(s) ({FIXTURES_DIR}) "
              f"and {len(library)} library manifest(s) ({LIBRARY_DIR}).")
        return 1
    print(f"OK: {len(manifests)} component manifest(s) and {len(fixtures)} registry fixture(s) "
          f"({FIXTURES_DIR}) and {len(library)} library manifest(s) ({LIBRARY_DIR}) checked.")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Reviewer and personal-data gate for component manifests")
    parser.add_argument("--base", help="the commit to compare with; CI passes the base of the pull request")
    sys.exit(run(base=parser.parse_args().base))

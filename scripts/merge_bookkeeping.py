#!/usr/bin/env python3
"""Resolve merge conflicts in the bookkeeping files by row ID (GOV-100).

Files: docs/PLAN.md, docs/open-questions.md, docs/decisions/INDEX.md. Inside each
conflict hunk every line must be a table row with an ID. A row changed on one side
only takes that side; a row changed on both sides must be identical. Rows that only
one side added are kept: the first parent's (the branch's, ours) first, then the
second parent's (main's), each in its own order. Anything else stops the helper
and nothing is written. Deterministic, local git only, no network.

Usage, inside a merge of main that stopped on conflicts:
    git merge origin/main
    python3 scripts/merge_bookkeeping.py
    git commit --no-edit
scripts/check_merge_bookkeeping.py re-runs expected_files() to verify the merge.
"""
import os
import re
import subprocess
import sys
import tempfile

ROW_ID = {
    "docs/PLAN.md": re.compile(r"^([A-Z]{2,4}-\d+)$"),
    "docs/open-questions.md": re.compile(r"^(Q-\d+)$"),
    "docs/decisions/INDEX.md": re.compile(r"^\[(ADR-\d{4})[^\]]*\]\([^)]*\)$"),
}


class Stop(Exception):
    """The merge cannot be resolved row-wise; the caller writes nothing."""


def git(*args, check=True):
    r = subprocess.run(["git", *args], capture_output=True)
    if check and r.returncode != 0:
        raise Stop(f"git {' '.join(args)} failed: {r.stderr.decode(errors='replace').strip()}")
    return r


def row_id(path, line):
    if not line.startswith("|"):
        return None
    m = ROW_ID[path].match(line.split("|")[1].strip())
    return m.group(1) if m else None


def blob(commit, path):
    r = git("show", f"{commit}:{path}", check=False)
    if r.returncode != 0:
        raise Stop(f"{path}: missing in {commit[:12]} (added or deleted on one side); resolve by hand")
    return r.stdout


def diff3(path, ours, base, theirs):
    """git merge-file output with diff3 markers (exit code = number of conflicts)."""
    with tempfile.TemporaryDirectory() as d:
        names = []
        for name, data in (("ours", ours), ("base", base), ("theirs", theirs)):
            names.append(os.path.join(d, name))
            with open(names[-1], "wb") as f:
                f.write(data)
        r = subprocess.run(["git", "merge-file", "-p", "--diff3", "-L", "ours", "-L", "base",
                            "-L", "theirs", *names], capture_output=True)
    if r.returncode < 0 or r.returncode > 127:
        raise Stop(f"{path}: git merge-file failed")
    return r.stdout.decode("utf-8")


def keyed(path, lines):
    out = {}
    for line in lines:
        rid = row_id(path, line)
        if rid is None:
            raise Stop(f"{path}: conflict outside table rows: {line.strip()[:80]!r}")
        if rid in out:
            raise Stop(f"{path}: {rid} appears twice in one side of a conflict")
        out[rid] = line
    return out


def resolve_hunk(path, base, ours, theirs):
    b, o, t = keyed(path, base), keyed(path, ours), keyed(path, theirs)
    result = []
    for rid in list(o) + [r for r in t if r not in o]:
        ov, tv, bv = o.get(rid), t.get(rid), b.get(rid)
        if ov is None or tv is None:  # one side lacks the row
            only = tv if ov is None else ov
            if bv is None:
                result.append(only)  # added on one side
            elif only != bv:
                raise Stop(f"{path}: {rid} deleted on one side and changed on the other")
            continue  # deleted on one side, unchanged on the other: stays deleted
        if ov == tv or ov == bv:
            result.append(tv)
        elif tv == bv:
            result.append(ov)
        else:
            raise Stop(f"{path}: {rid} changed differently on both sides; resolve by hand")
    return result


def resolve_text(path, merged):
    out, i, lines = [], 0, merged.splitlines(keepends=True)
    while i < len(lines):
        if not lines[i].startswith("<<<<<<< ours"):
            if lines[i].startswith(("|||||||", "=======", ">>>>>>>")):
                raise Stop(f"{path}: unexpected conflict marker at line {i + 1}")
            out.append(lines[i])
            i += 1
            continue
        parts, cur, i = {"ours": [], "base": [], "theirs": []}, "ours", i + 1
        while i < len(lines) and not lines[i].startswith(">>>>>>> theirs"):
            if lines[i].startswith("||||||| base"):
                cur = "base"
            elif lines[i].startswith("=======") and cur == "base":
                cur = "theirs"
            else:
                parts[cur].append(lines[i])
            i += 1
        if i == len(lines) or cur != "theirs":
            raise Stop(f"{path}: conflict markers do not parse")
        out += resolve_hunk(path, parts["base"], parts["ours"], parts["theirs"])
        i += 1
    return "".join(out)


def check_no_new_duplicates(path, text, ours, theirs):
    def counts(s):
        c = {}
        for line in s.splitlines():
            rid = row_id(path, line)
            if rid:
                c[rid] = c.get(rid, 0) + 1
        return c
    co, ct = counts(ours.decode("utf-8")), counts(theirs.decode("utf-8"))
    for rid, n in counts(text).items():
        if n > max(co.get(rid, 0), ct.get(rid, 0)):
            raise Stop(f"{path}: {rid} would appear {n} times; renumber one side by hand")


def merge_tree(ours, theirs):
    """(auto-merged tree id, conflicted paths) for a merge of theirs into ours."""
    r = git("merge-tree", "--write-tree", "--name-only", "--no-messages", ours, theirs, check=False)
    if r.returncode not in (0, 1):
        raise Stop(f"git merge-tree failed: {r.stderr.decode(errors='replace').strip()}")
    lines = r.stdout.decode().splitlines()
    return lines[0], sorted(set(p for p in lines[1:] if p))


def expected_files(ours, theirs, others_ok=False):
    """{path: resolved bytes} for every conflicted bookkeeping path, or raise Stop.

    A conflict in any other path raises Stop unless others_ok (the helper leaves
    those for the person; the check never allows them)."""
    bases = git("merge-base", "--all", ours, theirs).stdout.decode().split()
    if len(bases) != 1:
        raise Stop(f"{len(bases)} merge bases; resolve by hand")
    _, conflicted = merge_tree(ours, theirs)
    other = [p for p in conflicted if p not in ROW_ID]
    if other and not others_ok:
        raise Stop("conflicts outside the bookkeeping files: " + ", ".join(other))
    out = {}
    for path in (p for p in conflicted if p in ROW_ID):
        o, b, t = blob(ours, path), blob(bases[0], path), blob(theirs, path)
        text = resolve_text(path, diff3(path, o, b, t))
        check_no_new_duplicates(path, text, o, t)
        out[path] = text.encode("utf-8")
    return out


def main():
    if git("rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode != 0:
        print("No merge in progress. Run `git merge origin/main` first.", file=sys.stderr)
        return 2
    try:
        files = expected_files("HEAD", "MERGE_HEAD", others_ok=True)
        unmerged = set(git("diff", "--name-only", "--diff-filter=U").stdout.decode().splitlines())
        if not set(files) <= unmerged:
            raise Stop("a bookkeeping file is no longer in conflict; was it edited already?")
    except Stop as e:
        print(f"STOP: {e}. Nothing was changed.", file=sys.stderr)
        return 1
    for path, data in files.items():
        with open(path, "wb") as f:
            f.write(data)
        git("add", "--", path)
        print(f"resolved {path} by row ID")
    left = sorted(unmerged - set(files))
    if left:
        print("Still in conflict, resolve by hand: " + ", ".join(left))
        print("A hand-resolved merge is not clean under ADR-0102 item 7; it needs the re-review.")
    else:
        print("Now run: git commit --no-edit")
    return 0


if __name__ == "__main__":
    sys.exit(main())

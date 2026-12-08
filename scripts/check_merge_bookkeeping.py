#!/usr/bin/env python3
"""Check that every merge of main into a PR branch is clean or row-resolved (GOV-100).

For each merge commit in BASE..HEAD whose second parent is on main (an ancestor of
BASE), the merge commit's tree must equal git's automatic merge with only the
conflicted bookkeeping files replaced by what scripts/merge_bookkeeping.py
produces. Any other difference (a hand edit, a conflict elsewhere, a row-wise
stop) is FAIL. Prints PASS, FAIL or SKIP per merge commit; exits 1 on any FAIL or
error (fail closed). This is the evidence ADR-0102 item 7 reads as a clean merge.

Usage: check_merge_bookkeeping.py --base <main sha> --head <PR head sha>
"""
import argparse
import sys

from merge_bookkeeping import Stop, expected_files, git, merge_tree


def check_merge(commit, p1, p2):
    """None when the merge is clean or row-resolved, else the reason it is not."""
    try:
        files = expected_files(p1, p2)
        auto_tree, _ = merge_tree(p1, p2)
    except Stop as e:
        return str(e)
    changed = git("diff-tree", "-r", "--name-only", "--no-renames", auto_tree, commit)
    for path in changed.stdout.decode().splitlines():
        if path not in files:
            return f"{path} differs from git's automatic merge (hand edit)"
    for path, data in files.items():
        if git("show", f"{commit}:{path}", check=False).stdout != data:
            return f"{path} differs from the row-wise resolution (hand edit)"
        modes = {git("ls-tree", c, "--", path).stdout.split()[0] for c in (p1, commit)}
        if len(modes) != 1:
            return f"{path} changed file mode"
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", required=True, help="main commit the PR targets")
    ap.add_argument("--head", required=True, help="PR head commit")
    args = ap.parse_args(argv)
    failed = False
    try:
        if git("rev-parse", "--is-shallow-repository").stdout.strip() != b"false":
            raise Stop("shallow clone; fetch with fetch-depth 0")
        base = git("rev-parse", "--verify", f"{args.base}^{{commit}}").stdout.decode().strip()
        head = git("rev-parse", "--verify", f"{args.head}^{{commit}}").stdout.decode().strip()
        merges = git("rev-list", "--merges", "--parents", "--reverse", f"{base}..{head}")
        rows = [line.split() for line in merges.stdout.decode().splitlines()]
    except Stop as e:
        print(f"FAIL (setup): {e}")
        return 1
    for commit, *parents in rows:
        short = commit[:12]
        if len(parents) != 2:
            reason = f"{len(parents)} parents; only two-parent merges are checked"
        elif git("merge-base", "--is-ancestor", parents[1], base, check=False).returncode:
            print(f"SKIP {short}: second parent is not on main, not a merge of main")
            continue
        else:
            try:
                reason = check_merge(commit, *parents)
            except Exception as e:  # fail closed on anything unexpected
                reason = f"error: {e!r}"
        if reason is None:
            print(f"PASS {short}: clean or row-resolved merge of main")
        else:
            failed = True
            print(f"FAIL {short}: {reason}")
    if not rows:
        print("PASS: no merge commits in the PR")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

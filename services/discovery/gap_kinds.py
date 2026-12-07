"""The gap-analysis kinds for discovery (BPL-075): read once from `contracts/gap-analysis-kinds.json` (ADR-0101).

Gap analysis, the quote and owner approval import `KINDS` (report order) and `RIGID_KINDS` (statutory, RULES 21, 30) from
here and define no list of their own (`gap_analysis/tests/test_kinds_one_source.py`). The module reads data only and
imports no service code, so quote and owner approval reach the kinds without the gap analysis package. A missing, broken
or inconsistent file fails at import, also under `-O`, never with an empty set.
"""
import json
import re
from pathlib import Path

CONTRACT = Path(__file__).resolve().parents[2] / "contracts" / "gap-analysis-kinds.json"


_KIND = re.compile(r"[a-z_]+")


def _no_repeated_keys(pairs):
    """json.loads keeps the last of two equal keys; the contract refuses them (a second `rigid` must not win)."""
    keys = [k for k, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("repeated key")
    return dict(pairs)


def read(path: Path = CONTRACT) -> tuple[tuple[str, ...], frozenset[str]]:
    """`(kinds, rigid)` from the contract file; ImportError if it is not a well-formed contract."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_no_repeated_keys)
        kinds, rigid = doc["kinds"], doc["rigid"]
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise ImportError(f"gap kinds contract unreadable: {path}: {exc}") from None
    for name, items in (("kinds", kinds), ("rigid", rigid)):
        if not isinstance(items, list) or not items or not all(isinstance(k, str) and _KIND.fullmatch(k) for k in items):
            raise ImportError(f"gap kinds contract: {name} must be a non-empty list of non-empty strings in [a-z_]")
        if len(set(items)) != len(items):
            raise ImportError(f"gap kinds contract: {name} repeats a kind")
    if not set(rigid) <= set(kinds):
        raise ImportError("gap kinds contract: rigid must be a subset of kinds")
    return tuple(kinds), frozenset(rigid)


KINDS, RIGID_KINDS = read()

"""contracts/updates-stream.md names exactly what the code sends (OPR-027)."""
import re
from pathlib import Path

from agui import notifications as n
from agui import updates as u

DOC = (Path(__file__).resolve().parents[4] / "contracts/updates-stream.md").read_text(encoding="utf-8")


def _words(label: str) -> set:
    m = re.search(r"`%s`: ([^.;(]*)" % label, DOC)
    assert m, label
    return set(re.findall(r"`([a-z_]+)`", m.group(1)))


def test_path_and_custom_names():
    assert f"`POST {u.PATH}`" in DOC
    for name in u.UPDATES_CUSTOM_NAMES:
        assert f"| `{name}` |" in DOC


def test_vocabularies_match_code():
    assert _words("surface") == set(n.SURFACES)
    assert _words("kind") == set(n.KINDS)
    assert _words("change") == set(n.CHANGES)
    assert _words("severity") == set(n.SEVERITIES)
    assert _words("refType") == set(n.REF_TYPES)
    assert set(re.findall(r"`([a-z]+)`", re.search(r"`params` keys are (.*?):", DOC).group(1))) == set(n.ALLOWED_PARAMS)


def test_value_fields_match_code():
    ok, value = n.check(n.Notification(id="n_1", tenant_id="t", surface="board", kind="item_created", change="created",
                                       severity="info", ref_type="card", ref_id="card_1", params={},
                                       audience_subjects=("u",), audience_roles=(), seq=1), "t", frozenset({"board"}))
    assert ok == "ok"
    row = re.search(r"\| `notification.new` \| (.*?) \|", DOC).group(1)
    assert set(re.findall(r"`(\w+)`", row)) == set(value) | {"message", "cursor"}


def test_limits_match_code():
    assert f"{u.MAX_BODY_BYTES // 1024} KiB" in DOC
    assert f"{n.MAX_PARAM_CHARS} characters" in DOC

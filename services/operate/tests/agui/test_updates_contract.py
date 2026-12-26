"""contracts/updates-stream.md names exactly what the code sends (OPR-027)."""
import ast
import re
from pathlib import Path

from agui import notifications as n
from agui import updates as u

CONTRACTS = Path(__file__).resolve().parents[4] / "contracts"
DOC = (CONTRACTS / "updates-stream.md").read_text(encoding="utf-8")
LIST = (CONTRACTS / "README.md").read_text(encoding="utf-8")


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
    kib = re.search(r"at most (\d+) KiB", DOC)
    assert kib and int(kib.group(1)) * 1024 == u.MAX_BODY_BYTES
    assert f"{n.MAX_PARAM_CHARS} characters" in DOC
    alive, pause = u.UpdatesConfig.alive_seconds, u.UpdatesConfig.poll_seconds
    assert f"after every {alive:g} s without any bytes ({alive + pause:g} s when" in DOC


def test_the_version_is_the_newest_of_the_changelog_and_of_the_list():
    version = re.search(r"^Version: (\S+)$", DOC, re.M).group(1)
    assert re.findall(r"^- (\d+\.\d+\.\d+) \(", DOC.split("## Changelog")[1], re.M)[0] == version
    assert f"[updates-stream.md](updates-stream.md) | {version} |" in LIST


def _sent_keys(name: str) -> set:
    """The value keys the producer builds for one custom frame, read from its source."""
    tree = ast.parse(Path(u.__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "custom" and len(node.args) == 2
                and isinstance(node.args[0], ast.Constant) and node.args[0].value == name
                and isinstance(node.args[1], ast.Dict)):
            return {k.value for k in node.args[1].keys}
    raise AssertionError(name)


def _row_keys(name: str) -> set:
    row = re.search(r"\| `%s` \| (.*?) \|" % re.escape(name), DOC)
    assert row, name
    return set(re.findall(r"`(\w+)`", row.group(1)))


def test_custom_rows_are_exactly_the_code_names():
    assert set(re.findall(r"^\| `([a-z][a-z0-9_]*\.[a-z][a-z0-9_]*)` \|", DOC, re.M)) == set(u.UPDATES_CUSTOM_NAMES)


def test_live_rows_match_code():
    assert _row_keys("live.update") == _sent_keys("live.update")
    assert _row_keys("live.ping") == _sent_keys("live.ping")


def test_body_surface_list_matches_code():
    m = re.search(r"`surfaces` \(a non-empty list of (.*?)\)", DOC)
    assert m
    assert set(re.findall(r"`([a-z]+)`", m.group(1))) == set(n.SURFACES)

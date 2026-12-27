import json
import pytest
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import phase_exit_check as p  # noqa: E402

HEAD = "Author: eldon\nTool and model: claude-code / sonnet-5.5\nPhase exit: 1A\n"


def rows(**status):
    return [{"ID": k, "Status": v, "Gate": "G0"} for k, v in status.items()]


def test_plan_rows_must_exist_and_be_done():
    r = rows(**{"GOV-001": "done", "GOV-002": "doing"})
    assert p.plan_rows_problems(r, ["GOV-001"]) == []
    assert "GOV-002 is doing" in p.plan_rows_problems(r, ["GOV-002"])[0]
    assert "does not exist" in p.plan_rows_problems(r, ["GOV-999"])[0]


def test_a_gate_needs_every_row_in_that_gate_done():
    r = rows(**{"GOV-001": "done", "GOV-002": "todo"})
    assert any("GOV-002" in o for o in p.plan_rows_problems(r, [], gate="G0"))
    assert p.plan_rows_problems(rows(**{"GOV-001": "done"}), [], gate="G0") == []


def test_evidence_needs_pass_with_a_note():
    good = HEAD + "- E1: PASS ledger matches\n- E2: PASS arabic pdf reviewed\nReviewed by: partner (codex-5)\n"
    assert p.evidence_problems(good, ["E1", "E2"]) == []
    assert any("E2" in o for o in p.evidence_problems(HEAD + "- E1: PASS ok\nReviewed by: partner (x)\n", ["E1", "E2"]))
    assert any("note" in o for o in p.evidence_problems(HEAD + "- E1: PASS\nReviewed by: partner (x)\n", ["E1"]))


def test_a_fail_line_blocks_even_with_a_pass_line():
    t = HEAD + "- E1: PASS fine\n- E1: FAIL mismatch\nReviewed by: partner (x)\n"
    assert any("not PASS" in o for o in p.evidence_problems(t, ["E1"]))


def test_empty_evidence_list_does_not_pass():
    assert any("no evidence" in o for o in p.evidence_problems(HEAD + "Reviewed by: partner (x)\n", []))


def test_reviewer_must_be_other_founder_or_other_model():
    ev = "- E1: PASS checked ledger\n"
    assert p.evidence_problems(HEAD + ev + "Reviewed by: partner (sonnet-5.5)\n", ["E1"]) == []
    assert p.evidence_problems(HEAD + ev + "Reviewed by: eldon (opus-5.5)\n", ["E1"]) == []
    same = p.evidence_problems(HEAD + ev + "Reviewed by: eldon (sonnet-5.5)\n", ["E1"])
    assert any("reviewer must be" in o for o in same)
    assert any("Reviewed by" in o for o in p.evidence_problems(HEAD + ev, ["E1"]))


def test_exit_header_must_be_in_the_first_lines(tmp_path):
    a = tmp_path / "a.md"
    b = tmp_path / "b.md"
    c = tmp_path / "c.md"
    a.write_text("Phase exit: 1A\n")
    b.write_text("Phase exit: 1B\n")
    c.write_text("x\n" * 40 + "Phase exit: 2\n")
    assert p.find_exit_log("1B", [a, b]) == b
    assert p.find_exit_log("2", [a, b, c]) is None


def test_missing_or_bad_criteria_file(tmp_path):
    assert p.load_criteria(tmp_path / "none.json")[0] is None
    bad = tmp_path / "bad.json"
    bad.write_text("{")
    assert "invalid JSON" in p.load_criteria(bad)[1]
    ok = tmp_path / "ok.json"
    ok.write_text('{"phases": {"0": {"title": "t"}}}')
    assert p.load_criteria(ok)[0] == {"0": {"title": "t"}}


def test_market_release_rows_skip_a_gate_only_when_their_market_is_excluded():
    r = [{"ID": "CMP-001", "Status": "done", "Gate": "G1", "Item": "x", "Depends": "-"},
         {"ID": "CMP-004", "Status": "todo", "Gate": "G1", "Item": "ZATCA; Market release: SA.", "Depends": "-"},
         {"ID": "CMP-057", "Status": "todo", "Gate": "G1", "Item": "y; Market release: SA, AE.", "Depends": "-"}]
    assert p.plan_rows_problems(r, [], gate="G1", excluded={"SA": "ADR-0076", "AE": "ADR-0076"}) == []
    only_sa = p.plan_rows_problems(r, [], gate="G1", excluded={"SA": "ADR-0076"})
    assert len(only_sa) == 1 and "CMP-057" in only_sa[0]
    assert len(p.plan_rows_problems(r, [], gate="G1")) == 2


def test_a_gate_row_may_not_depend_on_a_market_release_row():
    r = [{"ID": "INF-001", "Status": "done", "Gate": "G1", "Item": "x", "Depends": "CMP-071"},
         {"ID": "CMP-071", "Status": "todo", "Gate": "G0", "Item": "y; Market release: SA.", "Depends": "-"}]
    out = p.plan_rows_problems(r, [], gate="G1", excluded={"SA": "ADR-0076"})
    assert any("depends on market-release row CMP-071" in o for o in out)


def test_a_market_release_phase_needs_every_row_tagged_with_it():
    r = [{"ID": "CMP-004", "Status": "done", "Gate": "G1", "Item": "a; Market release: SA."},
         {"ID": "CMP-011", "Status": "todo", "Gate": "G3", "Item": "b; Market release: AE."},
         {"ID": "CMP-057", "Status": "todo", "Gate": "G3", "Item": "c; Market release: SA, AE."}]
    sa = p.plan_rows_problems(r, [], market="SA")
    assert len(sa) == 1 and "CMP-057" in sa[0]
    assert len(p.plan_rows_problems(r, [], market="AE")) == 2


ADR_OK = "# ADR\n\nStatus: Accepted\nApproved by: both founders (Saudi Arabia SA, UAE AE)\nExcluded markets: SA, AE\n\n## Context\n"
ADR_HEAD = "# ADR\n\n"
ADR_TAIL = "\nApproved by: both founders (Saudi Arabia SA, UAE AE)\nExcluded markets: SA, AE\n\n## Context\n"


def accepted_decisions(tmp_path):
    dec = tmp_path / "decisions"
    dec.mkdir()
    (dec / "ADR-0076-phase-1-module-scope.md").write_text(ADR_OK)
    return dec


def test_excluded_markets_come_from_the_criteria_file(tmp_path):
    dec = accepted_decisions(tmp_path)
    f = tmp_path / "c.json"
    f.write_text('{"phases": {}, "excluded_markets": {"SA": "ADR-0076 item 2"}}')
    assert p.load_excluded_markets(f, dec) == {"SA": "ADR-0076 item 2"}
    assert p.load_excluded_markets(tmp_path / "none.json", dec) == {}


def test_the_market_tag_must_end_the_item_and_name_whole_codes():
    def mk(item):
        return p.release_markets({"Item": item})
    assert mk("x; Market release: SA, AE.") == {"SA", "AE"}
    assert mk("Egypt work; see Market release: SA rows later") == set()
    assert mk("Market release: SAUDI") == set()


def test_an_excluded_market_without_an_adr_is_ignored_and_reported(tmp_path):
    dec = accepted_decisions(tmp_path)
    f = tmp_path / "c.json"
    for body in ('{"SA": ""}', '["SA"]', '{"SA": "no reference"}'):
        f.write_text('{"phases": {}, "excluded_markets": %s}' % body)
        assert p.load_excluded_markets(f, dec) == {}
        assert p.excluded_market_problems(f, dec)
    f.write_text('{"phases": {}, "excluded_markets": {"SA": "ADR-0076 item 2"}}')
    assert p.excluded_market_problems(f, dec) == []


def test_an_excluded_market_needs_a_known_code_and_an_existing_adr_file(tmp_path):
    dec = tmp_path / "decisions"
    dec.mkdir()
    (dec / "ADR-0076-phase-1-module-scope.md").write_text(ADR_OK)
    f = tmp_path / "c.json"
    f.write_text('{"phases": {}, "excluded_markets": {"SA": "ADR-0076 item 2", "KW": "ADR-0076", "AE": "ADR-0999"}}')
    assert p.load_excluded_markets(f, dec) == {"SA": "ADR-0076 item 2"}
    out = p.excluded_market_problems(f, dec)
    assert len(out) == 2
    assert any("KW is not one of SA, AE, EG, QA" in o for o in out)
    assert any("AE cites ADR-0999, which has no file" in o for o in out)


def test_an_exclusion_is_honoured_only_when_the_cited_adr_is_accepted(tmp_path):
    dec = tmp_path / "decisions"
    dec.mkdir()
    adr = dec / "ADR-0076-phase-1-module-scope.md"
    f = tmp_path / "c.json"
    f.write_text('{"phases": {}, "excluded_markets": {"SA": "ADR-0076 item 2"}}')
    for status, ok in (("Proposed", False), ("Superseded", False), ("", False), ("accepted", True), ("Accepted", True), ("Accepted.", False)):
        adr.write_text(ADR_HEAD + "Status: %s" % status + ADR_TAIL)
        assert bool(p.load_excluded_markets(f, dec)) is ok, status
        assert bool(p.excluded_market_problems(f, dec)) is (not ok), status
    adr.write_text(ADR_HEAD + "Status: Proposed" + ADR_TAIL)
    assert "not one Status: Accepted" in p.excluded_market_problems(f, dec)[0]
    adr.write_text("no status line here")
    assert p.load_excluded_markets(f, dec) == {}


@pytest.mark.parametrize("text", (
    "Status: Accepted with conditions", "Status: Accepted (superseded by ADR-0099)", "Status: Accepted | Superseded",
    "Status: Accepted\nStatus: Superseded by ADR-0099", "Status: Accepted was hoped for\nStatus: Proposed",
    "Status:\nAccepted", "Status: Proposed\nStatus: Accepted", "no status", "",
    "Status: Accepted\nStatus: Accepted", "Status: Accepted."))
def test_an_adr_status_other_than_exactly_accepted_is_not_accepted(tmp_path, text):
    adr = tmp_path / "ADR-0076-x.md"
    adr.write_text(ADR_HEAD + text + ADR_TAIL, encoding="utf-8")
    assert p._adr_accepted(adr) is False


@pytest.mark.parametrize("text", ("Status: Accepted", "status: accepted", "Status:  Accepted  "))
def test_an_adr_with_only_accepted_status_lines_is_accepted(tmp_path, text):
    adr = tmp_path / "ADR-0076-x.md"
    adr.write_text(ADR_HEAD + text + ADR_TAIL, encoding="utf-8")
    assert p._adr_accepted(adr) is True


def test_an_unreadable_adr_or_criteria_file_is_refused_not_a_crash(tmp_path):
    dec = tmp_path / "decisions"
    dec.mkdir()
    (dec / "ADR-0076-x.md").write_bytes(b"Status: Accepted\n\xff\xfe")
    f = tmp_path / "c.json"
    f.write_text('{"phases": {}, "excluded_markets": {"SA": "ADR-0076"}}')
    assert p.load_excluded_markets(f, dec) == {} and p.excluded_market_problems(f, dec)
    f.write_bytes(b'{"phases": {}}\xff')
    assert p.load_excluded_markets(f, dec) == {}
    data, err = p.load_criteria(f)
    assert data is None and err


TAGGED_ROWS = {
    "SA": {"LEG-007", "LEG-011", "CMP-004", "CMP-007", "CMP-008", "CMP-010", "CMP-013", "CMP-016", "CMP-018",
           "CMP-049", "CMP-065", "CMP-066", "CMP-067", "CMP-068", "LEG-026"},
    "AE": {"CMP-011", "CMP-012", "CMP-014", "CMP-046", "DSC-029", "LEG-011"},
}


def test_the_set_of_market_release_rows_in_the_plan_is_pinned():
    """Adding or removing a `Market release:` tag in docs/PLAN.md changes what gates skip, so it needs this
    list changed in the same PR (RULES 48; GOV-088 round-1 finding 2)."""
    rows, _ = p.parse_plan()
    found = {m: set() for m in TAGGED_ROWS}
    for r in rows:
        for m in p.release_markets(r):
            found.setdefault(m, set()).add(r["ID"])
    assert found == TAGGED_ROWS


def test_skipped_market_release_rows_are_listed():
    r = [{"ID": "CMP-001", "Status": "done", "Gate": "G1", "Item": "x"},
         {"ID": "CMP-004", "Status": "todo", "Gate": "G1", "Item": "a; Market release: SA."},
         {"ID": "CMP-057", "Status": "todo", "Gate": "G1", "Item": "b; Market release: SA, AE."},
         {"ID": "CMP-099", "Status": "todo", "Gate": "G3", "Item": "c; Market release: SA."}]
    assert p.skipped_release_rows(r, "G1", {"SA": "ADR-0076"}) == ["CMP-004"]
    assert p.skipped_release_rows(r, "G1", {"SA": "ADR-0076", "AE": "ADR-0076"}) == ["CMP-004", "CMP-057"]
    assert p.skipped_release_rows(r, "G1", {}) == []
    assert p.skipped_release_rows(r, None, {"SA": "ADR-0076"}) == []


def test_main_skips_an_excluded_market_row_and_prints_it(tmp_path, monkeypatch, capsys):
    dec = tmp_path / "decisions"
    dec.mkdir()
    (dec / "ADR-0076-phase-1-module-scope.md").write_text(ADR_OK)
    crit = tmp_path / "criteria.json"
    log = tmp_path / "exit.md"
    log.write_text(HEAD.replace("1A", "G1") + "- G1-1: PASS sandbox ok\nReviewed by: partner (codex-5)\n")
    r = [{"ID": "CMP-001", "Status": "done", "Gate": "G1", "Item": "x", "Depends": "-"},
         {"ID": "CMP-004", "Status": "todo", "Gate": "G1", "Item": "ZATCA; Market release: SA.", "Depends": "-"}]
    monkeypatch.setattr(p, "CRITERIA", crit)
    monkeypatch.setattr(p, "DECISIONS", dec)
    monkeypatch.setattr(p, "exclusion_record_problems", lambda *a: [])  # the record is tested in the GOV-088 (a) tests
    monkeypatch.setattr(p, "parse_plan", lambda: (r, []))
    monkeypatch.setattr(p, "log_files", lambda: [log])
    monkeypatch.setattr(sys, "argv", ["phase_exit_check.py", "--phase", "G1", "--skip-run"])
    phases = '"phases": {"G1": {"gate": "G1", "evidence": [{"id": "G1-1", "text": "t"}]}}'
    crit.write_text('{%s, "excluded_markets": {"SA": "ADR-0076 item 2"}}' % phases)
    assert p.main() == 2
    out = capsys.readouterr().out
    assert "skipped market-release rows (market excluded): CMP-004" in out
    assert "NOT CLOSED" not in out
    crit.write_text('{%s, "excluded_markets": {}}' % phases)
    assert p.main() == 1
    out = capsys.readouterr().out
    assert "skipped market-release rows" not in out
    assert "plan row CMP-004 (gate G1) is todo, must be done" in out


# GOV-092: the tag is read only at the end of the Item, and any edit of a tag is flagged (review-512 M1).

def test_the_market_tag_needs_word_boundaries_on_both_sides():
    def mk(item):
        return p.release_markets({"Item": item})
    assert mk("x; NotMarket release: SA.") == set()
    assert mk("x; Market release: SA_X") == set()
    assert mk("x; Market release: SA, AEX.") == set()
    assert mk("Market release: AE") == {"AE"}


PLANTED_BAD_TAGS = [
    "Egypt work; see Market release: SA rows later",
    "x; market release: SA.",
    "x; Market release: SAUDI.",
    "x; Market-release: AE.",
    "x; Market release: KW.",
    "x; Market release: SA. Market release: AE.",
    "x; NotMarket release: SA.",
]


def test_a_planted_bad_market_tag_is_reported():
    r = [{"ID": f"CMP-{900 + i}", "Item": item} for i, item in enumerate(PLANTED_BAD_TAGS)]
    r.append({"ID": "CMP-999", "Item": "fine; Market release: SA, AE."})
    r.append({"ID": "CMP-998", "Item": "untagged Egypt row"})
    out = p.malformed_tag_problems(r)
    assert len(out) == len(PLANTED_BAD_TAGS)
    assert not any("CMP-999" in o or "CMP-998" in o for o in out)


def test_the_real_plan_has_no_malformed_market_tag():
    rows, _ = p.parse_plan()
    assert p.malformed_tag_problems(rows) == []


def test_market_tag_changes_compares_base_and_head():
    base = [{"ID": "CMP-001", "Item": "a; Market release: SA."}, {"ID": "CMP-002", "Item": "b"},
            {"ID": "CMP-003", "Item": "c; Market release: SA."}, {"ID": "CMP-004", "Item": "d; Market release: AE."},
            {"ID": "CMP-005", "Item": "e; Market release: SA."}]
    base.append({"ID": "CMP-008", "Item": "h"})  # an untagged row deleted in the same diff counts
    head = [{"ID": "CMP-001", "Item": "a reworded; Market release: SA."}, {"ID": "CMP-002", "Item": "b; Market release: SA."},
            {"ID": "CMP-003", "Item": "c"}, {"ID": "CMP-004", "Item": "d; Market release: SA, AE."},
            {"ID": "CMP-006", "Item": "f; Market release: AE."}, {"ID": "CMP-007", "Item": "g"}]
    assert p.market_tag_changes(base, head) == {
        "CMP-001": ({"SA"}, {"SA"}),  # a kept tag does not cover a rewritten Item (Fable review of #530)
        "CMP-002": (set(), {"SA"}), "CMP-003": ({"SA"}, set()), "CMP-004": ({"AE"}, {"SA", "AE"}),
        "CMP-008": (set(), set()),
        "CMP-005": ({"SA"}, set()), "CMP-006": (set(), {"AE"})}


def test_a_tag_change_needs_a_log_line_citing_an_existing_adr(tmp_path):
    dec = accepted_decisions(tmp_path)
    (dec / "ADR-0076-phase-1-module-scope.md").write_text("# ADR\n\nStatus: Accepted\n\nMarket tag: CMP-004 -> SA\nMarket tag: CMP-057 -> SA, AE\n")
    ch = {"CMP-004": (set(), {"SA"}), "CMP-057": ({"SA"}, {"SA", "AE"})}
    assert len(p.tag_change_problems(ch, [], dec)) == 2
    ok = "Market tag change: CMP-004, CMP-057 (ADR-0076 item 3)\n"
    assert p.tag_change_problems(ch, ["intro\n" + ok], dec) == []
    assert p.tag_change_problems(ch, ["Market tag change: CMP-004 (ADR-0076)\n", "Market tag change: CMP-057 (ADR-0076)\n"], dec) == []
    for bad in ("Market tag change: CMP-004, CMP-057\n",            # no ADR
                "Market tag change: CMP-004, CMP-057 (ADR-0999)\n",  # ADR has no file
                "Market tag change: CMP-0044, CMP-057 (ADR-0076)\n",  # not the same ID
                "see Market tag change: CMP-004, CMP-057 (ADR-0076)\n"):  # not at line start
        out = p.tag_change_problems(ch, [bad], dec)
        assert any("CMP-004" in o for o in out), bad
    assert p.tag_change_problems({}, [], dec) == []


def _git(cwd, *args):
    import subprocess
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@example.invalid", "PATH": __import__("os").environ["PATH"]})


def _adr(dec, n, status, body=""):
    (dec / f"ADR-{n}-x.md").write_text(f"# ADR\n\nStatus: {status}\n\n{body}\n")


def test_the_cited_adr_must_be_accepted_and_state_the_row(tmp_path):
    dec = tmp_path / "decisions"
    dec.mkdir()
    _adr(dec, "0001", "Superseded", "Market tag: CMP-004 -> SA")
    _adr(dec, "0002", "Accepted", "nothing relevant here")
    _adr(dec, "0003", "Accepted", "Row CMP-004 moves to the Saudi release.\nMarket tag: CMP-004 -> SA")
    _adr(dec, "0004", "Accepted", "Only the market SA is named.")
    _adr(dec, "0005", "Accepted", "SA and AE rows move.\nMarket tag: CMP-0044 -> SA")
    ch = {"CMP-004": (set(), {"SA"})}
    line = "Market tag change: CMP-004 (ADR-%s)\n"
    assert p.tag_change_problems(ch, [line % "0001"], dec)   # Superseded
    assert p.tag_change_problems(ch, [line % "0002"], dec)   # unrelated
    assert p.tag_change_problems(ch, [line % "0003"], dec) == []   # resulting tag stated
    assert p.tag_change_problems(ch, [line % "0004"], dec)   # only the market code named: not enough
    assert p.tag_change_problems(ch, [line % "0005"], dec)   # markets and a longer ID only


def test_a_log_line_inside_a_code_fence_or_comment_does_not_count(tmp_path):
    dec = tmp_path / "decisions"
    dec.mkdir()
    _adr(dec, "0003", "Accepted", "Market tag: CMP-004 -> SA")
    ch = {"CMP-004": (set(), {"SA"})}
    line = "Market tag change: CMP-004 (ADR-0003)\n"
    for text in ("```\n" + line + "```\n", "~~~text\n" + line + "~~~\n", "<!--\n" + line + "-->\n",
                 "<!-- " + line.strip() + " -->\n", "```\n" + line):  # an unclosed fence hides the rest
        assert p.tag_change_problems(ch, [text], dec), text
    assert p.tag_change_problems(ch, ["```\ncode\n```\n" + line], dec) == []


def test_tag_guard_main_refuses_a_base_that_is_not_the_merge_base(monkeypatch, capsys):
    shas = {"git merge-base origin/main HEAD": "a" * 40, "git rev-parse --verify HEAD^{commit}": "b" * 40,
            "git rev-parse --verify GOOD^{commit}": "a" * 40}
    monkeypatch.setattr(p, "run", lambda cmd: (0, shas.get(" ".join(cmd), "")) if " ".join(cmd) in shas else (1, ""))
    monkeypatch.setattr(p, "tag_guard", lambda base, draft=False: [])
    assert p.tag_guard_main("HEAD") == 1
    assert "merge base" in capsys.readouterr().out
    assert p.tag_guard_main("GOOD") == 0
    assert "a" * 40 in capsys.readouterr().out  # the PASS line prints the full resolved base
    assert p.tag_guard_main(None) == 0
    assert "a" * 40 in capsys.readouterr().out


PLAN_HEAD = "| ID | Item | Part | Gate | Depends | Owner | Status |\n|---|---|---|---|---|---|---|\n"


def test_tag_guard_compares_the_plan_with_a_git_base(tmp_path):
    root = tmp_path / "repo"
    (root / "docs" / "log").mkdir(parents=True)
    (root / "docs" / "decisions").mkdir()
    (root / "docs" / "decisions" / "ADR-0076-x.md").write_text("Status: Accepted\n\nMarket tag: CMP-004 -> none\nMarket tag: CMP-009 -> SA\n")
    plan = root / "docs" / "PLAN.md"
    plan.write_text(PLAN_HEAD + "| CMP-004 | ZATCA; Market release: SA. | Compliance | G1 | - | partner | todo |\n"
                    "| CMP-009 | Egypt e-invoicing | Compliance | G1 | - | partner | todo |\n")
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    assert p.tag_guard("HEAD", root) == []
    plan.write_text(PLAN_HEAD + "| CMP-004 | ZATCA | Compliance | G1 | - | partner | todo |\n"
                    "| CMP-009 | Egypt e-invoicing; Market release: SA. | Compliance | G1 | - | partner | todo |\n")
    assert p.tag_guard("HEAD", root) == []  # the recorded result reads the committed plan only
    out = p.tag_guard("HEAD", root, draft=True)
    assert len(out) == 2 and any("CMP-004" in o for o in out) and any("CMP-009" in o for o in out)
    (root / "docs" / "log" / "2026-12-05-eldon-x.md").write_text("Market tag change: CMP-004, CMP-009 (ADR-0076)\n")
    assert p.tag_guard("HEAD", root, draft=True) == []
    plan.write_text(PLAN_HEAD + "| CMP-004 | ZATCA; Market release: SAUDI. | Compliance | G1 | - | partner | todo |\n"
                    "| CMP-009 | Egypt e-invoicing; Market release: SA. | Compliance | G1 | - | partner | todo |\n")
    assert any("CMP-004" in o and "malformed" in o for o in p.tag_guard("HEAD", root, draft=True))
    assert p.tag_guard("no-such-ref", root)  # an unreadable base fails closed


def test_tag_guard_counts_only_logs_added_since_the_base(tmp_path):
    root = tmp_path / "repo"
    (root / "docs" / "log").mkdir(parents=True)
    (root / "docs" / "decisions").mkdir()
    (root / "docs" / "decisions" / "ADR-0076-x.md").write_text("Status: Accepted\n\nMarket tag: CMP-004 -> SA\n")
    old = root / "docs" / "log" / "2026-12-01-eldon-old.md"
    old.write_text("old log\n")
    plan = root / "docs" / "PLAN.md"
    plan.write_text(PLAN_HEAD + "| CMP-004 | ZATCA | Compliance | G1 | - | partner | todo |\n")
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    _git(root, "tag", "base")
    plan.write_text(PLAN_HEAD + "| CMP-004 | ZATCA; Market release: SA. | Compliance | G1 | - | partner | todo |\n")
    old.write_text("old log\n- Market tag change: CMP-004 (ADR-0076)\n")  # an edited old log does not count
    assert p.tag_guard("base", root, draft=True)
    new = root / "docs" / "log" / "2026-12-05-eldon-new.md"
    new.write_text("- Market tag change: CMP-004 (ADR-0076)\n")  # a bullet is accepted
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "head")
    assert p.tag_guard("base", root) == []  # a committed new log counts
    plan.write_text(PLAN_HEAD + "| CMP-004 | ZATCA | Compliance | G1 | - | partner | todo |\n"
                    "| CMP-004 | ZATCA; Market release: SA. | Compliance | G1 | - | partner | todo |\n")
    assert any("duplicate" in o for o in p.tag_guard("base", root, draft=True))
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "dup")
    assert any("duplicate" in o for o in p.tag_guard("base", root))  # plan errors are not thrown away


def test_one_tag_parser_classifies_and_validates():
    # two tag mentions: malformed, and therefore not read as tagged or skipped (Sam's #530 finding 6)
    r = {"ID": "CMP-901", "Item": "Market release: EG; then Market release: SA.", "Gate": "G1", "Status": "todo"}
    assert p.malformed_tag_problems([r])
    assert p.release_markets(r) == set()
    assert p.skipped_release_rows([r], "G1", {"SA": "ADR-0076"}) == []
    assert p.plan_rows_problems([r], [], "G1", {"SA": "ADR-0076"})  # it keeps blocking its gate


def test_fences_and_comments_are_parsed_in_source_order(tmp_path):
    dec = tmp_path / "decisions"
    dec.mkdir()
    _adr(dec, "0003", "Accepted", "Market tag: CMP-004 -> SA")
    ch = {"CMP-004": (set(), {"SA"})}
    line = "Market tag change: CMP-004 (ADR-0003)\n"
    # (a) a mixed marker is not a closing fence: the example stays inside the fence (Sam's #530 finding 3a)
    assert p.tag_change_problems(ch, ["```\n" + line + "```~~~\n"], dec)
    assert p.tag_change_problems(ch, ["~~~~\n" + line + "~~~\n"], dec)  # a shorter marker does not close
    # (b) GOV-092 fix of the independent read: a counted log with any `<!--` is refused, whatever surrounds it, so the
    # fence-in-comment, comment-in-fence and trailing-comment shapes that used to pass are all refused now
    assert p.tag_change_problems(ch, ["<!--\n```\n-->\n" + line], dec)
    assert p.tag_change_problems(ch, ["<!-- ``` -->\n" + line], dec)
    assert p.tag_change_problems(ch, ["```\n<!--\n```\n" + line], dec)
    assert p.tag_change_problems(ch, [line.strip() + " <!-- note -->\n"], dec)


def test_the_cited_adr_must_state_the_rows_resulting_tag(tmp_path):
    dec = tmp_path / "decisions"
    dec.mkdir()
    _adr(dec, "0010", "Accepted", "Row CMP-004 moves to the Saudi release.")  # names the row only
    _adr(dec, "0011", "Accepted", "Market tag: CMP-004, CMP-005 -> SA\nMarket tag: CMP-006 -> SA, AE\n"
                                  "- Market tag: CMP-007 -> none")
    _adr(dec, "0012", "Accepted", "```\nMarket tag: CMP-004 -> SA\n```")  # an example in a fence
    line = "Market tag change: %s (ADR-%s)\n"
    sa = {"CMP-004": (set(), {"SA"})}
    assert p.tag_change_problems(sa, [line % ("CMP-004", "0010")], dec)  # mention without the change
    assert p.tag_change_problems(sa, [line % ("CMP-004", "0012")], dec)
    assert p.tag_change_problems(sa, [line % ("CMP-004", "0011")], dec) == []
    assert p.tag_change_problems({"CMP-005": ({"SA"}, {"SA"})}, [line % ("CMP-005", "0011")], dec) == []
    assert p.tag_change_problems({"CMP-006": ({"AE"}, {"SA", "AE"})}, [line % ("CMP-006", "0011")], dec) == []
    assert p.tag_change_problems({"CMP-006": (set(), {"SA"})}, [line % ("CMP-006", "0011")], dec)  # other tag
    assert p.tag_change_problems({"CMP-007": ({"SA"}, set())}, [line % ("CMP-007", "0011")], dec) == []
    assert p.tag_change_problems({"CMP-004": ({"SA"}, set())}, [line % ("CMP-004", "0011")], dec)  # says SA


def test_tag_guard_reads_committed_snapshots_and_labels_the_working_tree_a_draft(tmp_path, monkeypatch, capsys):
    root = tmp_path / "repo"
    (root / "docs" / "log").mkdir(parents=True)
    (root / "docs" / "decisions").mkdir()
    plan = root / "docs" / "PLAN.md"
    plan.write_text(PLAN_HEAD + "| CMP-004 | ZATCA | Compliance | G1 | - | partner | todo |\n")
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    _git(root, "tag", "base")
    plan.write_text(PLAN_HEAD + "| CMP-004 | ZATCA; Market release: SA. | Compliance | G1 | - | partner | todo |\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "tag")
    assert p.tag_guard("base", root)
    # an untracked log and an uncommitted ADR do not count for the recorded result (Sam's #530 finding 1)
    (root / "docs" / "decisions" / "ADR-0076-x.md").write_text("Status: Accepted\n\nMarket tag: CMP-004 -> SA\n")
    (root / "docs" / "log" / "2026-12-05-eldon-new.md").write_text("Market tag change: CMP-004 (ADR-0076)\n")
    assert p.tag_guard("base", root)
    assert p.tag_guard("base", root, draft=True) == []
    # an uncommitted plan edit does not count either: the committed plan is still compared
    plan.write_text(PLAN_HEAD + "| CMP-004 | ZATCA | Compliance | G1 | - | partner | todo |\n")
    assert p.tag_guard("base", root)
    _git(root, "checkout", "-q", "--", "docs/PLAN.md")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "log and adr")
    assert p.tag_guard("base", root) == []
    # main: a working-tree run says DRAFT and never exits 0
    sha = "a" * 40
    monkeypatch.setattr(p, "run", lambda cmd: (0, sha))
    monkeypatch.setattr(p, "tag_guard", lambda base, draft=False: [])
    assert p.tag_guard_main(None, draft=True) == 2
    assert "DRAFT" in capsys.readouterr().out
    assert p.tag_guard_main(None) == 0
    assert "DRAFT" not in capsys.readouterr().out


def test_an_indented_code_block_in_the_adr_does_not_cover(tmp_path):
    dec = tmp_path / "decisions"
    dec.mkdir()
    _adr(dec, "0020", "Accepted", "Example:\n\n    Market tag: CMP-004 -> SA\n")
    _adr(dec, "0021", "Accepted", "Example:\n\n\tMarket tag: CMP-004 -> SA\n")
    _adr(dec, "0022", "Accepted", "   Market tag: CMP-004 -> SA\n")  # any indentation is not a record line
    ch = {"CMP-004": (set(), {"SA"})}
    line = "Market tag change: CMP-004 (ADR-%s)\n"
    assert p.tag_change_problems(ch, [line % "0020"], dec)
    assert p.tag_change_problems(ch, [line % "0021"], dec)
    assert p.tag_change_problems(ch, [line % "0022"], dec)


def _ch():
    return {"CMP-004": (set(), {"SA"})}


LOGLINE = "Market tag change: CMP-004 (ADR-0003)\n"


def _dec(tmp_path, body, status="Accepted"):
    dec = tmp_path / "decisions"
    dec.mkdir(parents=True, exist_ok=True)
    _adr(dec, "0003", status, body)
    return dec


def test_a_non_utf8_committed_file_is_refused_not_a_crash(tmp_path):
    root = tmp_path / "repo"
    (root / "docs" / "log").mkdir(parents=True)
    (root / "docs" / "decisions").mkdir()
    (root / "docs" / "decisions" / "ADR-0003-x.md").write_bytes(b"Status: Accepted\nMarket tag: CMP-004 -> SA\n")
    plan = root / "docs" / "PLAN.md"
    plan.write_text(PLAN_HEAD + "| CMP-004 | ZATCA | Compliance | G1 | - | partner | todo |\n")
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    _git(root, "tag", "base")
    plan.write_text(PLAN_HEAD + "| CMP-004 | ZATCA; Market release: SA. | Compliance | G1 | - | partner | todo |\n")
    (root / "docs" / "log" / "2026-12-05-eldon-new.md").write_text(LOGLINE)
    (root / "docs" / "decisions" / "ADR-0099-bad.md").write_bytes(b"\xff\xfe Status: Accepted\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "head")
    assert p.tag_guard("base", root) == []  # a bad ADR is skipped, the good one still covers
    (root / "docs" / "log" / "2026-12-05-eldon-bad.md").write_bytes(b"\xff\xfe\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "badlog")
    assert p.tag_guard("base", root)  # a bad log is a problem line, not a crash
    assert p.tag_guard("base", root, draft=True)
    plan.write_bytes(b"\xff\xfe")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "badplan")
    assert p.tag_guard("base", root)
    assert p.tag_guard("base", root, draft=True)
    assert p._adr_texts(root / "docs" / "decisions")  # unreadable ADR skipped


def test_draft_without_tag_guard_is_an_argument_error(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["phase_exit_check.py", "--draft"])
    with pytest.raises(SystemExit) as e:
        p.main()
    assert e.value.code == 2


@pytest.mark.parametrize("opener", ("``` <!-- -->", "~~~ <!-- x -->"))
def test_a_fence_opener_with_a_comment_in_its_info_string_still_opens(tmp_path, opener):
    dec = _dec(tmp_path, "Market tag: CMP-004 -> SA")
    close = opener[:3]
    assert p.tag_change_problems(_ch(), [opener + "\n" + LOGLINE + close + "\n"], dec)
    assert "Market tag: CMP-004 -> SA" not in p._live_text(opener + "\nMarket tag: CMP-004 -> SA\n" + close + "\n")
    assert p.tag_change_problems(_ch(), ["<!-- ``` -->\n" + LOGLINE], dec)  # refused: any `<!--` in a counted log


@pytest.mark.parametrize("body", ("- ```\n  Market tag: CMP-004 -> SA\n  ```", "1. ```\n   Market tag: CMP-004 -> SA\n   ```"))
def test_an_adr_tag_line_in_a_list_item_fence_does_not_cover(tmp_path, body):
    assert p.tag_change_problems(_ch(), [LOGLINE], _dec(tmp_path, body))


@pytest.mark.parametrize("wrap", ("<script>%s</script>", "<? %s ?>", "<![CDATA[ %s ]]>", "<style>%s</style>",
                                  "<template>%s</template>", "<textarea>%s</textarea>", "<title>%s</title>",
                                  "<pre>%s</pre>", "<pre class=x>\n%s\n</pre>", "<code>%s</code>", "<xmp>%s</xmp>",
                                  "<listing>%s</listing>", "<plaintext>%s", "<PRE>%s</PRE>"))
def test_a_record_inside_a_raw_html_block_is_refused(tmp_path, wrap):
    dec = _dec(tmp_path, "Market tag: CMP-004 -> SA")
    out = p.tag_change_problems(_ch(), [wrap % LOGLINE.strip() + "\n", "<script>\n" + LOGLINE + "</script>\n"], dec)
    assert out and any("raw HTML block not allowed in a tag record" in o for o in out)
    bad_adr = _dec(tmp_path / "b", wrap % "Market tag: CMP-004 -> SA")
    assert p.tag_change_problems(_ch(), [LOGLINE], bad_adr)
    assert p.tag_change_problems(_ch(), [LOGLINE], dec) == []


def test_a_citation_that_resolves_to_two_files_is_refused(tmp_path):
    """Review of #530 at d0c74440, Medium 1: one ADR number, two files; one Accepted and covering, one conflicting."""
    dec = tmp_path / "decisions"
    dec.mkdir()
    (dec / "ADR-0003-a.md").write_text("Status: Accepted\nMarket tag: CMP-004 -> SA\n")
    assert p.tag_change_problems(_ch(), [LOGLINE], dec) == []
    (dec / "ADR-0003-b.md").write_text("Status: Accepted\nMarket tag: CMP-004 -> AE\n")
    assert p.tag_change_problems(_ch(), [LOGLINE], dec)
    (dec / "ADR-0003-b.md").write_text("Status: Accepted\nMarket tag: CMP-004 -> SA\n")
    assert p.tag_change_problems(_ch(), [LOGLINE], dec)  # even two agreeing files are not one resolved ADR
    assert p.tag_change_problems(_ch(), [LOGLINE], {"ADR-0003-a.md": "Status: Accepted\nMarket tag: CMP-004 -> SA\n",
                                                    "ADR-0003-b.md": "Status: Accepted\nMarket tag: CMP-004 -> SA\n"})


def test_a_citation_that_resolves_to_an_unreadable_file_is_refused_not_skipped(tmp_path):
    dec = tmp_path / "decisions"
    dec.mkdir()
    (dec / "ADR-0003-a.md").write_text("Status: Accepted\nMarket tag: CMP-004 -> SA\n")
    (dec / "ADR-0003-b.md").write_bytes(b"\xff\xfe\n")  # not UTF-8: it still counts as a file under the number
    assert p._adr_texts(dec)["ADR-0003-b.md"] is None
    assert p.tag_change_problems(_ch(), [LOGLINE], dec)
    (dec / "ADR-0003-b.md").unlink()
    assert p.tag_change_problems(_ch(), [LOGLINE], dec) == []
    (dec / "ADR-0003-a.md").write_bytes(b"\xff\xfe\n")
    assert p.tag_change_problems(_ch(), [LOGLINE], dec)  # the only file is unreadable


def test_the_snapshot_reading_keeps_an_unreadable_adr_so_the_citation_is_refused(tmp_path):
    root = tmp_path / "r"
    (root / "docs" / "decisions").mkdir(parents=True)
    (root / "docs" / "decisions" / "ADR-0003-a.md").write_text("Status: Accepted\nMarket tag: CMP-004 -> SA\n")
    (root / "docs" / "decisions" / "ADR-0003-b.md").write_bytes(b"\xff\xfe\n")
    assert p._adr_texts(root / "docs" / "decisions")["ADR-0003-b.md"] is None


@pytest.mark.parametrize("text", ("**Status:** Proposed\n<!--\nStatus: Accepted\n-->", " Status: Proposed\n```\nStatus: Accepted\n```",
                                  "Status : Superseded\n<!--\nStatus: Accepted\n-->", "Status: Proposed\n<!--\nStatus: Accepted\n-->",
                                  "<!--\nStatus: Accepted\n-->"))
def test_status_is_read_from_live_text_and_every_line_must_agree(text):
    assert p._status_accepted("# ADR\n\n" + text + "\n") is False


def test_status_accepts_markdown_decorated_accepted_lines():
    assert p._status_accepted("**Status:** Accepted\n") is True
    assert p._status_accepted("Status: Accepted\n") is True


def test_every_real_adr_is_still_read_as_its_own_status():
    import re as _re
    files = sorted(p.DECISIONS.glob("ADR-*.md"))
    assert len(files) >= 77
    for f in files:
        t = f.read_text(encoding="utf-8")
        old = _re.findall(r"^Status:[ \t]*(.*)$", t, _re.MULTILINE | _re.IGNORECASE)  # the earlier plain reading
        was = bool(old) and all(v.strip().rstrip(".").strip().lower() == "accepted" for v in old)
        assert p._status_accepted(t) is was, f.name


def test_record_lines_do_not_cross_newlines(tmp_path):
    dec = _dec(tmp_path, "Market tag:\n\n    CMP-004 -> SA")
    assert p.tag_change_problems(_ch(), [LOGLINE], dec)
    dec2 = _dec(tmp_path / "x", "Market tag: CMP-004 ->\n    SA")
    assert p.tag_change_problems(_ch(), [LOGLINE], dec2)
    ok = _dec(tmp_path / "y", "Market tag: CMP-004 -> SA")
    for log in ("Market tag change:\nCMP-004 (ADR-0003)\n", "Market tag change: CMP-004 (ADR-0003\n)\n",
                "Market tag change: CMP-004 (ADR-0003 item\n more)\n"):
        assert p.tag_change_problems(_ch(), [log], ok), log
    for sep in ("\u2028", "\x85", "\x0c"):
        assert p._live_text("a" + sep + "b").count("\n") == 1  # one line, not split on exotic separators
    assert p._live_text("a\r\nb\rc\n").split("\n")[:3] == ["a", "b", "c"]
    assert p.tag_change_problems(_ch(), ["Market tag change: CMP-004 (ADR-0003 item 3)\r\n"], ok) == []


@pytest.mark.parametrize("body", ("Market tag: CMP-004 -> none\nMarket tag: CMP-004 -> SA", "Market tag: CMP-004 -> SA, SA",
                                  "Market tag: CMP-004 -> SA\nMarket tag: CMP-004 -> AE"))
def test_an_adr_stating_contradictory_tags_does_not_cover(tmp_path, body):
    assert p.tag_change_problems(_ch(), [LOGLINE], _dec(tmp_path, body))
    assert p.tag_change_problems(_ch(), [LOGLINE], _dec(tmp_path / "ok", "Market tag: CMP-004 -> SA\nMarket tag: CMP-004 -> SA")) == []


def test_a_cited_adr_must_be_one_accepted_file(tmp_path):
    dec = tmp_path / "decisions"
    dec.mkdir()
    (dec / "ADR-0003-a.md").write_text("Status: Accepted\nMarket tag: CMP-004 -> SA\n")
    (dec / "ADR-0003-b.md").write_text("Status: Proposed\n")
    assert p.tag_change_problems(_ch(), [LOGLINE], dec)
    (dec / "ADR-0003-b.md").write_text("Status: Accepted\n")
    assert p.tag_change_problems(_ch(), [LOGLINE], dec)  # two files under one number: not uniquely resolved (Sam, #530)
    (dec / "ADR-0003-b.md").unlink()
    assert p.tag_change_problems(_ch(), [LOGLINE], dec) == []


def test_status_only_in_the_body_or_a_missing_approved_by_is_not_accepted(tmp_path):
    adr = tmp_path / "ADR-0076-x.md"
    adr.write_text("# ADR\nApproved by: both\n\n## Context\nStatus: Accepted\n", encoding="utf-8")
    assert p._adr_accepted(adr) is False
    adr.write_text("# ADR\n\nStatus: Accepted\n\n## Context\nApproved by: both founders\n", encoding="utf-8")
    assert p._adr_accepted(adr) is False


def test_an_approved_by_line_that_says_pending_is_not_accepted(tmp_path):
    adr = tmp_path / "ADR-0127-x.md"
    for line in ("pending (both founders accept in writing)", "Pending", "  PENDING: x"):
        adr.write_text("# ADR\n\nStatus: Accepted\nApproved by: " + line + "\n\n## Context\n", encoding="utf-8")
        assert p._adr_accepted(adr) is False, line
    adr.write_text("# ADR\n\nStatus: Accepted\nApproved by: the partner, not pending\n\n## Context\n", encoding="utf-8")
    assert p._adr_accepted(adr) is True


def test_the_cited_adr_must_record_the_exclusion_of_that_market(tmp_path):
    adr = tmp_path / "ADR-0076-x.md"
    adr.write_text(ADR_HEAD + "Status: Accepted" + "\nApproved by: both founders\nExcluded markets: EG\n\n## Context\nx\n", encoding="utf-8")
    assert p._adr_accepted(adr) is True and p._adr_accepted(adr, "SA") is False and p._adr_accepted(adr, "EG") is True
    adr.write_text(ADR_OK, encoding="utf-8")
    assert p._adr_accepted(adr, "SA") is True and p._adr_accepted(adr, "AE") is True and p._adr_accepted(adr, "QA") is False


def test_an_accepted_adr_that_only_mentions_the_market_does_not_exclude_it(tmp_path):
    """Sam's #512 finding 1: an Accepted ADR about UAE payroll must not authorise skipping the UAE release rows."""
    adr = tmp_path / "ADR-0090-uae-payroll.md"
    adr.write_text("# ADR\n\nStatus: Accepted\nApproved by: both founders\n\n## Context\nUAE (AE) payroll uses WPS.\n",
                   encoding="utf-8")
    assert p._adr_accepted(adr) is True and p._adr_accepted(adr, "AE") is False
    dec = tmp_path / "decisions"
    dec.mkdir()
    (dec / adr.name).write_text(adr.read_text(encoding="utf-8"), encoding="utf-8")
    f = tmp_path / "c.json"
    f.write_text('{"phases": {}, "excluded_markets": {"AE": "ADR-0090"}}')
    assert p.load_excluded_markets(f, dec) == {}
    assert "Excluded markets header line that lists this market" in p.excluded_market_problems(f, dec)[0]


@pytest.mark.parametrize("lines", (
    "Excluded markets: SA, AE\nExcluded markets: AE",  # two exclusion lines
    "Excluded markets: SA and AE",  # not a plain code list
    "Excluded markets: SA, UAE",  # unknown code
    "Excluded markets: sa, ae",  # codes are upper case
    "Excluded markets: SA, AE (pending)",  # qualified
    "Excluded markets:",  # empty
    "<!--\nExcluded markets: SA, AE\n-->",  # hidden in an HTML comment
    "Owner: eldon\u2028Excluded markets: SA, AE",  # U+2028 inside another header line
    "Excluded markets: SA, AE\u2028 (not agreed)",  # #530 F2: the reader sees a qualified line
    "Excluded markets: SA, AE\x0c (not agreed)",  # so does a form feed
))
def test_a_malformed_or_repeated_exclusion_line_excludes_nothing(tmp_path, lines):
    adr = tmp_path / "ADR-0076-x.md"
    adr.write_text(ADR_HEAD + "Status: Accepted\nApproved by: both\n" + lines + "\n\n## Context\n", encoding="utf-8")
    assert p._adr_accepted(adr, "AE") is False


def test_an_exclusion_line_only_in_the_body_excludes_nothing(tmp_path):
    adr = tmp_path / "ADR-0076-x.md"
    adr.write_text(ADR_HEAD + "Status: Accepted\nApproved by: both\n\n## Decision\nExcluded markets: SA, AE\n", encoding="utf-8")
    assert p._adr_accepted(adr, "SA") is False
    adr.write_text(ADR_HEAD + "Status: Accepted\nApproved by: both\nexcluded market: SA\n\n## Decision\n", encoding="utf-8")
    assert p._adr_accepted(adr, "SA") is True and p._adr_accepted(adr, "AE") is False


def test_a_gate_row_may_not_depend_on_a_market_release_row_through_another_row():
    def row(i, dep, item="Work"):
        return {"ID": i, "Gate": "G3" if i != "B" else "G9", "Status": "done", "Depends": dep, "Item": item}
    rows = [row("A", "B"), row("B", "C"), row("C", "-", "Zakat; Market release: SA")]
    out = p.plan_rows_problems(rows, [], gate="G3", excluded=["SA"])
    assert len(out) == 1 and "depends on market-release row C" in out[0] and "A" in out[0]


def _committed_repo(tmp_path, adr_files):
    root = tmp_path / "repo"
    (root / "docs" / "log").mkdir(parents=True)
    (root / "docs" / "decisions").mkdir()
    plan = root / "docs" / "PLAN.md"
    plan.write_text(PLAN_HEAD + "| CMP-004 | ZATCA | Compliance | G1 | - | partner | todo |\n")
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    _git(root, "tag", "base")
    plan.write_text(PLAN_HEAD + "| CMP-004 | ZATCA; Market release: SA. | Compliance | G1 | - | partner | todo |\n")
    (root / "docs" / "log" / "2026-12-05-eldon-new.md").write_text(LOGLINE)
    for rel, text in adr_files.items():
        f = root / "docs" / "decisions" / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "tag")
    return root


GOOD_ADR = "Status: Accepted\nMarket tag: CMP-004 -> SA\n"


def test_the_committed_reader_keeps_same_basename_files_in_two_directories(tmp_path):
    """Review of #530 at 2aec6ceb, Medium 1: the committed reader keyed by basename, so a nested twin overwrote the file."""
    root = _committed_repo(tmp_path, {"ADR-0003-a.md": GOOD_ADR})
    assert p.tag_guard("base", root) == []
    root2 = _committed_repo(tmp_path / "two", {"ADR-0003-a.md": GOOD_ADR,
                                               "sub/ADR-0003-a.md": "Status: Accepted\nMarket tag: CMP-004 -> AE\n"})
    assert p.tag_guard("base", root2)
    # the working-tree reader sees the same two files
    assert p.tag_guard("base", root2, draft=True)
    dec = tmp_path / "d"
    (dec / "sub").mkdir(parents=True)
    (dec / "ADR-0003-a.md").write_text(GOOD_ADR)
    (dec / "sub" / "ADR-0003-a.md").write_text(GOOD_ADR)
    assert len(p._adr_texts(dec)) == 2
    assert p.tag_change_problems(_ch(), [LOGLINE], dec)


@pytest.mark.parametrize("wrap", ("<details>%s</details>", "<details><summary>x</summary>\n%s\n</details>",
                                  "<div hidden>%s</div>", '<div style="display:none">\n%s\n</div>',
                                  "<div>\n%s\n</div>", "<span>%s</span>", "<p hidden>%s", "<table><tr><td>%s</td></tr></table>",
                                  "<!-- x -->\n<section>\n%s\n</section>", "<DETAILS open>%s</DETAILS>"))
def test_a_record_inside_any_html_container_is_refused(tmp_path, wrap):
    dec = _dec(tmp_path, "Market tag: CMP-004 -> SA")
    out = p.tag_change_problems(_ch(), [wrap % LOGLINE.strip() + "\n"], dec)
    assert out  # an inline wrapper leaves no line-start record, so nothing covers the change
    if "\n%s\n" in wrap:
        assert any("raw HTML block not allowed in a tag record" in o or "HTML comment opener" in o for o in out)
    assert p.tag_change_problems(_ch(), [LOGLINE], _dec(tmp_path / "b", wrap % "Market tag: CMP-004 -> SA"))


def test_a_record_inside_an_html_comment_does_not_count(tmp_path):
    dec = _dec(tmp_path, "Market tag: CMP-004 -> SA")
    assert p.tag_change_problems(_ch(), ["<!--\n" + LOGLINE + "-->\n"], dec)


def test_html_named_in_inline_code_or_a_fence_does_not_refuse_a_valid_record(tmp_path):
    dec = _dec(tmp_path, "Market tag: CMP-004 -> SA")
    prose = "We never use `<details>` or ``<div hidden>`` here.\n\n```html\n<details>\nx\n</details>\n```\n"
    assert p.tag_change_problems(_ch(), [prose + LOGLINE], dec) == []
    adr = _dec(tmp_path / "b", "Market tag: CMP-004 -> SA\n\nNot `<pre>` or `<template>`.")
    assert p.tag_change_problems(_ch(), [LOGLINE], adr) == []
    # a real wrapper next to the inline-code mention still refuses
    assert p.tag_change_problems(_ch(), [prose + "<details>\n" + LOGLINE + "</details>\n"], dec)
    assert p.tag_change_problems(_ch(), [LOGLINE], _dec(tmp_path / "c", "`<b>` x\n<details>\nMarket tag: CMP-004 -> SA\n</details>"))


def test_an_escaped_backtick_does_not_open_a_code_span(tmp_path):
    dec = _dec(tmp_path, "Market tag: CMP-004 -> SA")
    for line in ("\\`<details>\\` x\n", "a \\`<details> b`\n", "\\\\\\`<details>\\` x\n"):
        assert p.tag_change_problems(_ch(), [line + "\n" + LOGLINE], dec), line  # own paragraph: tests the scanner
    assert p.tag_change_problems(_ch(), [LOGLINE], _dec(tmp_path / "b", "\\`<div hidden>\\`\nMarket tag: CMP-004 -> SA"))
    # an unescaped span still passes (in its own paragraph: the record's paragraph must be plain text, #530 recheck 2)
    assert p.tag_change_problems(_ch(), ["`<details>` x\n\n" + LOGLINE], dec) == []


def test_an_adr_in_a_subfolder_counts_for_uniqueness_but_never_satisfies_a_citation(tmp_path):
    only_sub = {"sub/ADR-0003-a.md": GOOD_ADR}
    assert p.tag_change_problems(_ch(), [LOGLINE], only_sub)
    assert p.tag_change_problems(_ch(), [LOGLINE], {"ADR-0003-a.md": GOOD_ADR}) == []
    assert p.tag_change_problems(_ch(), [LOGLINE], {"ADR-0003-a.md": GOOD_ADR, "sub/ADR-0003-b.md": GOOD_ADR})
    dec = tmp_path / "d"
    (dec / "sub").mkdir(parents=True)
    (dec / "sub" / "ADR-0003-a.md").write_text(GOOD_ADR)
    assert p.tag_change_problems(_ch(), [LOGLINE], dec)


# QA-038: odd logs and ADR headers fail closed with a report, never a crash.
def test_a_log_that_is_not_utf8_is_reported_not_a_crash(tmp_path):
    bad = tmp_path / "bad.md"
    good = tmp_path / "good.md"
    bad.write_bytes(b"Phase exit: 1A\n\xff\xfe\n")
    good.write_text("Phase exit: 1A\n", encoding="utf-8")
    problems = []
    assert p.find_exit_log("1A", [bad, good], problems) == good
    assert problems and "bad.md" in problems[0]
    assert p.find_exit_log("1A", [bad]) is None


@pytest.mark.parametrize("text", ("**Status:** Accepted", "- **Status:** Accepted", "**Status**: Accepted"))
def test_the_bold_status_header_form_is_read_like_the_plain_one(tmp_path, text):
    adr = tmp_path / "ADR-0076-x.md"
    adr.write_text(ADR_HEAD + text + ADR_TAIL, encoding="utf-8")
    assert p._adr_accepted(adr) is True
    adr.write_text(ADR_HEAD + text.replace("Accepted", "Proposed") + ADR_TAIL, encoding="utf-8")
    assert p._adr_accepted(adr) is False


@pytest.mark.parametrize("line", ("Superseded by: ADR-0099", "**Superseded by:** ADR-0099"))
def test_a_superseded_adr_is_not_accepted(tmp_path, line):
    adr = tmp_path / "ADR-0076-x.md"
    adr.write_text(ADR_HEAD + "Status: Accepted\n" + line + ADR_TAIL, encoding="utf-8")
    assert p._adr_accepted(adr) is False


def test_an_exclusion_line_inside_a_fence_or_comment_excludes_nothing(tmp_path):
    adr = tmp_path / "ADR-0076-x.md"
    for wrapped in ("```\nExcluded markets: SA\n```", "<!--\nExcluded markets: SA\n-->"):
        adr.write_text(ADR_HEAD + "Status: Accepted\nApproved by: both\n" + wrapped + "\n\n## Context\n", encoding="utf-8")
        assert p._adr_accepted(adr, "SA") is False, wrapped


def test_a_code_span_wrapped_over_two_lines_is_not_stripped_so_its_html_refuses(tmp_path):
    """independent read of #530, item 1b: a span across a line break may not form (table rows, list items), so it is never
    stripped; a document that wraps an inline span over two lines is refused (it can be written on one line)."""
    dec = _dec(tmp_path, "Market tag: CMP-004 -> SA")
    prose = "We never wrap evidence in `<details\nhidden>` blocks.\n\n"
    assert p.tag_change_problems(_ch(), [prose + LOGLINE], dec)
    assert p.tag_change_problems(_ch(), [LOGLINE], _dec(tmp_path / "b", "Market tag: CMP-004 -> SA\n\n" + prose))
    one = "We never wrap evidence in `<details hidden>` blocks.\n\n"
    assert p.tag_change_problems(_ch(), [one + LOGLINE], dec) == []


def test_an_unrelated_escaped_backtick_no_longer_refuses_the_whole_line(tmp_path):
    dec = _dec(tmp_path, "Market tag: CMP-004 -> SA")
    assert p.tag_change_problems(_ch(), ["Type \\` then `<details>` here.\n\n" + LOGLINE], dec) == []


@pytest.mark.parametrize("prose", (
    "x `\n<pre>\n` y\n",  # an HTML block line ends the paragraph, so no span forms
    "x `\n\n<details>` y\n",  # a blank line ends the paragraph
    "# h `\n<span hidden>` y\n",  # a heading is one line
    "a | `b\n<span hidden> | c`\n",  # table rows are one line each
    "- a `\n> <span hidden>` b\n",  # a quote marker starts a new block
    'See [a](/u "`") <span hidden>\nend</span> `\n',  # the link title takes the backtick first
    "See [a](/x`y) <span hidden>\nend</span> `\n",  # so does a link destination
    "[r]: /u \"`\" <span hidden> `\n",  # and a link reference definition
    "- a\n\n    text `x\n    <div hidden>` y\n",  # an indented list line can start an HTML block
    "10. item\n    text `x\n    <div hidden>` y\n",
    "mail <a`b@x.co> <span hidden> `\n",  # an autolink takes the backtick first
    'See [a](/u\n"`") <span hidden>\nend</span> `\n',  # a link title on the next line takes it too
    "See [a](\n/x`y) <span hidden> `\n",  # and a link destination on the next line
))
def test_a_span_that_would_cross_a_block_boundary_hides_nothing(tmp_path, prose):
    dec = _dec(tmp_path, "Market tag: CMP-004 -> SA")
    assert p.tag_change_problems(_ch(), [prose + LOGLINE], dec)


@pytest.mark.parametrize("prose", (
    '[x](a\\)b "`") <details> `\n',  # 1: an escaped ")" does not close the link destination
    "see http://a.example/` <details> ` end\n",  # 2: a bare URL autolink takes the backtick first
    "www.`\nu<details>`\n",  # 2b: so does a www. autolink, also over two lines
    "[x][`] <details> `\n\n[`]: /u\n",  # 3: a full reference label takes it too
    "| `x | <details> | y` |\n",  # 4: GFM splits table cells before it reads spans
    "- item `a\n  b` <details> `c`\n",  # 5: a declined span's closer opens no false span
))
def test_html_after_a_span_gfm_never_forms_is_found(prose):
    """Sam's #530 F1: in each case cmark-gfm emits a raw <details> element, so the scanner must find it."""
    assert p._has_html(prose) is True


def test_a_simple_link_before_a_code_span_still_lets_the_span_hide_html(tmp_path):
    dec = _dec(tmp_path, "Market tag: CMP-004 -> SA")
    assert p.tag_change_problems(_ch(), ["See [x](https://e.x/a) and `<pre>` here.\n\n" + LOGLINE], dec) == []


def test_an_exclusion_line_inside_an_html_wrapper_excludes_nothing(tmp_path):
    adr = tmp_path / "ADR-0076-x.md"
    adr.write_text(ADR_HEAD + "Status: Accepted\nApproved by: both\n<details>\nExcluded markets: SA\n</details>\n\n## Context\n",
                   encoding="utf-8")
    assert p._adr_accepted(adr, "SA") is False


def test_the_real_sa_ae_exclusion_binds_to_adr_0127(tmp_path):
    """Both real entries cite ADR-0127, and its real header excludes SA and AE and satisfies the real record once it
    is Accepted (whatever its status today, so accepting it does not turn this test red); a Proposed copy excludes
    nothing and fails the record."""
    raw = p._raw_excluded_markets(p.CRITERIA)
    assert all(str(raw[m]).startswith("ADR-0127") for m in ("SA", "AE")), raw
    src = next(p.DECISIONS.glob("ADR-0127-*.md")).read_text(encoding="utf-8")
    status = next(l for l in src.splitlines() if l.startswith("Status:"))
    for name, value, expect in (("acc", "Status: Accepted", True), ("prop", "Status: Proposed", False)):
        dec = tmp_path / name
        dec.mkdir()
        (dec / "ADR-0127-x.md").write_text(src.replace(status, value), encoding="utf-8")
        assert ({"SA", "AE"} <= set(p.load_excluded_markets(p.CRITERIA, dec))) is expect
        assert (p.exclusion_record_problems(p.CRITERIA, p.EXCLUSION_RECORD, dec) == []) is expect


# ---- #530 independent read: items 1 and 2 -------------------------------------------------------------------------------
def _hiding(raw):
    return p._ambiguous_hiding(raw)


ATTACK_LOGS = {
    "1a comment": "- item\n  ```\n<!--\n```\nMarket tag change: CMP-004 (ADR-0003)\n-->\n",
    "1a details": "- item\n  ```\n<details>\n```\nMarket tag change: CMP-004 (ADR-0003)\n",
    "1a ordered list": "1. item\n   ```\n<!--\n```\nMarket tag change: CMP-004 (ADR-0003)\n-->\n",
    "1a tilde": "- item\n  ~~~\n<!--\n~~~\nMarket tag change: CMP-004 (ADR-0003)\n-->\n",
    "1c code span opener": "x `<!--`\n<details>\n-->\nMarket tag change: CMP-004 (ADR-0003)\n",
    "1b table 1": "h\n:-:\nx `a\nb <details> `c\nMarket tag change: CMP-004 (ADR-0003)\n",
    "1b table 2": "| h |\n| - |\nx `a\nb <details> `c\nMarket tag change: CMP-004 (ADR-0003)\n",
}


@pytest.mark.parametrize("name", sorted(ATTACK_LOGS))
def test_attack_logs_from_the_independent_read_are_refused(tmp_path, name):
    dec = _dec(tmp_path, "Market tag: CMP-004 -> SA")
    assert p.tag_change_problems(_ch(), [ATTACK_LOGS[name]], dec)
    assert p.tag_change_problems(_ch(), [ATTACK_LOGS[name].replace("\r", "").replace("\n", "\r\n")], dec)


@pytest.mark.parametrize("body", ("- item\n  ```\n<!--\n```\nMarket tag: CMP-004 -> SA\n-->",
                                  "- item\n  ```\n<details>\n```\nMarket tag: CMP-004 -> SA",
                                  "x `<!--`\n<details>\n-->\nMarket tag: CMP-004 -> SA"))
def test_a_cited_adr_with_a_hidden_tag_line_does_not_cover(tmp_path, body):
    assert p.tag_change_problems(_ch(), [LOGLINE], _dec(tmp_path, body))


def test_a_cited_adr_with_a_harmless_comment_or_indented_fence_is_refused_but_a_clean_one_covers(tmp_path):
    assert p.tag_change_problems(_ch(), [LOGLINE], _dec(tmp_path, "Market tag: CMP-004 -> SA\n\n<!-- note -->"))
    assert p.tag_change_problems(_ch(), [LOGLINE], _dec(tmp_path / "b", "Market tag: CMP-004 -> SA\n\n  ```\nx\n  ```"))
    assert p.tag_change_problems(_ch(), [LOGLINE], _dec(tmp_path / "c", "Market tag: CMP-004 -> SA")) == []


@pytest.mark.parametrize("header", ("- item\n  ```\n<details>\n```\nExcluded markets: SA\n",
                                    "<!-- x -->\nExcluded markets: SA\n", "  ```\nx\n  ```\nExcluded markets: SA\n"))
def test_an_adr_header_with_a_comment_or_indented_fence_excludes_nothing(tmp_path, header):
    adr = tmp_path / "ADR-0076-x.md"
    adr.write_text(ADR_HEAD + "Status: Accepted\nApproved by: both\n" + header + "\n## Context\n", encoding="utf-8")
    assert p._adr_accepted(adr, "SA") is False


def test_legitimate_logs_still_pass(tmp_path):
    dec = _dec(tmp_path, "Market tag: CMP-004 -> SA")
    shown = "```\nMarket tag change: CMP-009 (ADR-0003)\n```\n"  # a column-0 fence that only shows an example
    assert p.tag_change_problems(_ch(), [shown + LOGLINE], dec) == []
    assert p.tag_change_problems(_ch(), ["Not `<div>` here.\n\n" + LOGLINE], dec) == []
    assert p.tag_change_problems(_ch(), ["- list item\n\n" + LOGLINE], dec) == []
    assert _hiding(shown) is False and _hiding("    code\n") is False


@pytest.mark.parametrize("raw", ("x <!-- y", "  ```", "   ~~~~ js", "- a\r\n  ```\r\n"))
def test_ambiguous_hiding_is_seen(raw):
    assert _hiding(raw) is True


def _repo_with_adrs(tmp_path, names):
    root = tmp_path / "r"
    (root / "docs" / "log").mkdir(parents=True)
    (root / "docs" / "decisions").mkdir()
    plan = root / "docs" / "PLAN.md"
    row = "| CMP-004 | ZATCA%s | Compliance | G1 | - | partner | todo |\n"
    plan.write_text(PLAN_HEAD + row % "")
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    _git(root, "tag", "base")
    plan.write_text(PLAN_HEAD + row % "; Market release: SA.")
    (root / "docs" / "log" / "l.md").write_text("Market tag change: CMP-004 (ADR-0900)\n", encoding="utf-8")
    for n in names:
        (root / "docs" / "decisions" / n).write_text(GOOD_ADR, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "work")
    return root


@pytest.mark.parametrize("twin", ("ADR-0900-a b.md", "ADR-0900-du\u00e9.md", "ADR-0900-x.MD", "adr-0900-y.md"))
def test_a_second_adr_file_under_one_number_is_refused_whatever_its_name(tmp_path, twin):
    root = _repo_with_adrs(tmp_path, ["ADR-0900-one.md", twin])
    assert any("CMP-004" in o for o in p.tag_guard("base", root))
    assert any("CMP-004" in o for o in p.tag_guard("base", root, draft=True))  # the draft reader agrees
    solo = _repo_with_adrs(tmp_path / "s", ["ADR-0900-one.md"])
    assert p.tag_guard("base", solo) == []


# ---- #530 re-check: gap A (fence closer with a non-ASCII space) and gap B (record inside a link or footnote) --------
def _gap_a(line, space, mark="```"):
    """A fence the renderer keeps open (only spaces and tabs may follow a closer), then a real <details>."""
    return f"{mark}\n{mark}{space}\n{mark}\n<details>\n{mark}\n\n{line}\n{mark}\n"


@pytest.mark.parametrize("space,mark", [(s, m) for s in (" ", "\f") for m in ("```", "~~~")])
def test_a_fence_closer_followed_by_a_non_ascii_space_does_not_close_it(tmp_path, space, mark):
    dec = _dec(tmp_path, "Market tag: CMP-004 -> SA")
    assert p.tag_change_problems(_ch(), [_gap_a(LOGLINE.strip(), space, mark)], dec)
    assert p.tag_change_problems(_ch(), [LOGLINE], _dec(tmp_path / "b", _gap_a("Market tag: CMP-004 -> SA", space, mark)))
    adr = tmp_path / "ADR-0076-x.md"
    adr.write_text(ADR_HEAD + "Status: Accepted\nApproved by: both\n\n" + _gap_a("Excluded markets: SA", space, mark)
                   + "\n## Context\n", encoding="utf-8")
    assert p._adr_accepted(adr, "SA") is False


def test_a_fence_closer_followed_by_ascii_spaces_still_closes(tmp_path):
    dec = _dec(tmp_path, "Market tag: CMP-004 -> SA")
    assert p.tag_change_problems(_ch(), ["```\nx\n``` \t\n\n" + LOGLINE], dec) == []


GAP_B = {  # {name: text with R where the counted line goes}; GitHub renders none of these records as text
    "reference title": "Intro.\n\n[x]: /u \"\nR\n\"\n",
    "single-quoted title": "Intro.\n\n[x]: /u '\nR\n'\n",
    "reference label": "Intro.\n\n[a\nR\nb]: /u\n",
    "footnote body": "Intro.\n\n[^1]: note\nR\n",
    "inline link title": "Intro.\n\n[a](/u \"t\nR\n\")\n",
    "image title": "Intro.\n\n![a](/u \"t\nR\n\")\n",
    "non-ascii blank line": "Intro.\n\n[x]: /u \"\n \nR\n\"\n",
}


@pytest.mark.parametrize("name", sorted(GAP_B))
def test_a_record_inside_a_link_title_reference_or_footnote_does_not_count(tmp_path, name):
    shape = GAP_B[name]
    dec = _dec(tmp_path, "Market tag: CMP-004 -> SA")
    assert p.tag_change_problems(_ch(), [shape.replace("R", LOGLINE.strip())], dec)
    assert p.tag_change_problems(_ch(), [LOGLINE], _dec(tmp_path / "b", shape.replace("R", "Market tag: CMP-004 -> SA")))
    adr = tmp_path / "ADR-0076-x.md"
    adr.write_text(ADR_HEAD + "Status: Accepted\nApproved by: both\n\n" + shape.replace("R", "Excluded markets: SA")
                   + "\n## Context\n", encoding="utf-8")
    assert p._adr_accepted(adr, "SA") is False


def test_a_link_on_the_record_line_itself_does_not_count(tmp_path):
    dec = _dec(tmp_path, "Market tag: CMP-004 -> SA")
    log = "Market tag change: x [a](/u \", CMP-004, (ADR-0003)\n\") end\n"  # GitHub shows only "x a end"
    assert p.tag_change_problems(_ch(), [log], dec)


def test_a_link_in_another_paragraph_still_lets_the_record_count(tmp_path):
    dec = _dec(tmp_path, "Market tag: CMP-004 -> SA\n\nSee [ADR-0076](ADR-0076-x.md).")
    for log in ("See [x](https://e.x/a).\n\n" + LOGLINE, "- see [x](u)\n \t\n- " + LOGLINE,
                LOGLINE + "\nSee [x](https://e.x/a).\n"):
        assert p.tag_change_problems(_ch(), [log], dec) == []
    # #530 second re-check: a link below the record in its own paragraph now refuses it (the paragraph must be plain)
    assert p.tag_change_problems(_ch(), [LOGLINE + "See [x](https://e.x/a).\n"], dec)
    adr = tmp_path / "ADR-0076-x.md"
    adr.write_text(ADR_HEAD + "Status: Accepted\nApproved by: both, see [r](u)\n\nExcluded markets: SA\n\n## Context\n",
                   encoding="utf-8")
    assert p._adr_accepted(adr, "SA") is True


def test_no_real_log_or_adr_counted_line_sits_under_a_bracket():
    for f in sorted(list(p.DECISIONS.glob("ADR-*.md")) + list((p.ROOT / "docs" / "log").glob("*.md"))):
        lines = p._live_text(f.read_text(encoding="utf-8")).split("\n")
        for i, l in enumerate(lines):
            if re.match(r"(?:[-*] )?(?:Market tag change|Market tag|Excluded markets?):", l):
                assert not p._bracket_above(lines, i), f"{f.name}:{i + 1}"


# ---- #530 second re-check: gap C (footnote container), D (table cells), E (math), hidden Status, plain paragraph ----
TAG = "Market tag: CMP-004 -> SA"
GAP_CE = {  # {name: text with R where the counted line goes}; GitHub renders none of these records as text
    "C footnote second paragraph": "Intro.\n\n[^1]: a\n\n    b\nR\n",
    "C footnote second paragraph list": "Intro.\n\n[^1]: a\n\n    - b\nR\n",
    "C footnote second paragraph quote": "Intro.\n\n[^1]: a\n\n    > b\nR\n",
    "C footnote empty first line": "Intro.\n\n[^1]:\n\n    b\nR\n",
    "E display math phantom": "Intro.\n\n$$\n\\phantom{\nR\n}\n$$\n",
}


@pytest.mark.parametrize("name", sorted(GAP_CE))
def test_a_record_in_a_footnote_container_or_math_block_does_not_count(tmp_path, name):
    shape = GAP_CE[name]
    dec = _dec(tmp_path, TAG)
    assert p.tag_change_problems(_ch(), [shape.replace("R", LOGLINE.strip())], dec)
    assert p.tag_change_problems(_ch(), [LOGLINE], _dec(tmp_path / "b", shape.replace("R", TAG)))
    adr = tmp_path / "ADR-0076-x.md"
    adr.write_text(ADR_HEAD + "Status: Accepted\nApproved by: both\n\n" + shape.replace("R", "Excluded markets: SA")
                   + "\n## Context\n", encoding="utf-8")
    assert p._adr_accepted(adr, "SA") is False


@pytest.mark.parametrize("log", (
    "| h |\n|---|\nMarket tag change: x | , CMP-004 (ADR-0003)\n",  # D: GitHub shows only "Market tag change: x"
    "h\n-|\nMarket tag change: x | , CMP-004 (ADR-0003)\n",
    "Market tag change: x $\\phantom{, CMP-004, (ADR-0003 }$)\n",  # E inline: the IDs sit inside inline math
    "Market tag change: x, CMP-004 (ADR-0003)\n",  # D: the ID group takes row IDs, commas and spaces only
))
def test_a_record_whose_ids_sit_in_a_dropped_table_cell_or_inline_math_does_not_count(tmp_path, log):
    assert p.tag_change_problems(_ch(), [log], _dec(tmp_path, TAG))


def test_every_real_plan_id_fits_the_narrowed_id_group(tmp_path):
    ids = [r["ID"] for r in p.parse_plan(p.ROOT / "docs" / "PLAN.md")[0]]
    assert ids and all(re.fullmatch(p.ROW_IDS, i) for i in ids), [i for i in ids if not re.fullmatch(p.ROW_IDS, i)]
    ch = {"CE-SEC-001": (set(), {"SA"})}
    dec = _dec(tmp_path, "Market tag: CE-SEC-001, CMP-004 -> SA")
    assert p.tag_change_problems(ch, ["Market tag change: CE-SEC-001, CMP-004 (ADR-0003)\n"], dec) == []


@pytest.mark.parametrize("status", (
    "Intro.\n\n[x]: /u \"\nStatus: Accepted\n\"\n",  # reference title: GitHub shows the ADR with no status line
    "Intro.\n\n[^1]: a\n\n    b\nStatus: Accepted\n",  # footnote second paragraph
    "Intro.\n\n[^1]: note\nStatus: Accepted\n",  # footnote first paragraph
    "Intro.\n\n$$\n\\phantom{\nStatus: Accepted\n}\n$$\n",  # math
))
def test_a_cited_adr_whose_only_status_line_is_hidden_does_not_cover(tmp_path, status):
    dec = tmp_path / "decisions"
    dec.mkdir()
    (dec / "ADR-0003-x.md").write_text(f"# ADR\n\n{status}\n{TAG}\n", encoding="utf-8")
    assert p.tag_change_problems(_ch(), [LOGLINE], dec)
    (dec / "ADR-0003-x.md").write_text(f"# ADR\n\nStatus: Accepted\n\n{TAG}\n", encoding="utf-8")
    assert p.tag_change_problems(_ch(), [LOGLINE], dec) == []


@pytest.mark.parametrize("fence", (  # gap F (#530 third re-check): a math fence inside a blockquote or list item
    "> ~~~math\n> \\phantom{\n> Status: Accepted\n> }\n> ~~~\n",
    "- ~~~math\n  \\phantom{\n  Status: Accepted\n  }\n",  # no closer
    "1.  ~~~math\n    \\phantom{\n    Status: Accepted\n    }\n    ~~~\n",  # 4-space content
    "1) ~~~math\n   \\phantom{\n   Status: Accepted\n   }\n",  # no closer: an indented closer reads as a top fence
    "+ ~~~math\n  \\phantom{\n  Status: Accepted\n  }\n",
    "-\t~~~math\n\t\\phantom{\n\tStatus: Accepted\n\t}\n\t~~~\n",  # tab after the marker
    "> - ~~~math\n>   \\phantom{\n>   Status: Accepted\n>   }\n>   ~~~\n",
    "> ```math\n> \\phantom{\n> Status: Accepted\n> }\n> ```\n",
))
def test_a_status_line_in_a_container_math_fence_does_not_cover(tmp_path, fence):
    dec = tmp_path / "decisions"
    dec.mkdir()
    (dec / "ADR-0003-x.md").write_text(f"# ADR\n\nState: Proposed, not agreed\n\n{fence}\n{TAG}\n", encoding="utf-8")
    assert p.tag_change_problems(_ch(), [LOGLINE], dec)


def test_every_real_accepted_adr_keeps_a_shown_status_line():
    shown = [f.name for f in sorted((p.ROOT / "docs" / "decisions").glob("ADR-*.md"))
             if p._status_accepted(t := f.read_text(encoding="utf-8")) and p._status_shown(t)]
    assert len(shown) >= 47, shown


PLAIN_BREAKERS = {  # one line in the record's paragraph (above or below it) that is not plain text
    "bracket below": "See [x](https://e.x/a).",
    "closing bracket": "a ] b",
    "dollar": "costs $5",
    "pipe": "a | b",
    "backtick": "run `x`",
    "angle": "a < b",
    "bang": "Done!",
    "quote": "> quoted",
    "tab indent": "\tindented",
    "four spaces": "    indented",
}


@pytest.mark.parametrize("name", sorted(PLAIN_BREAKERS))
@pytest.mark.parametrize("above", (True, False))
def test_the_record_paragraph_must_be_plain_text(tmp_path, name, above):
    extra = PLAIN_BREAKERS[name]
    dec = _dec(tmp_path, TAG)

    def para(rec):
        return f"Intro.\n\n{extra}\n{rec}\n" if above else f"Intro.\n\n{rec}\n{extra}\n"
    assert p.tag_change_problems(_ch(), [para(LOGLINE.strip())], dec)
    assert p.tag_change_problems(_ch(), [LOGLINE], _dec(tmp_path / "b", para(TAG)))
    if not extra.startswith(("\t", "    ")):  # after a blank line an indented line is code, which shows
        assert p.tag_change_problems(_ch(), [f"Intro.\n\n{extra}\n\n{LOGLINE}"], dec) == []  # another paragraph


def test_an_exclusion_line_under_math_excludes_nothing_but_backticks_above_it_still_count(tmp_path):
    adr = tmp_path / "ADR-0076-x.md"
    adr.write_text(ADR_HEAD + "Status: Accepted\nApproved by: both\ncosts $5\nExcluded markets: SA\n\n## Context\n",
                   encoding="utf-8")
    assert p._adr_accepted(adr, "SA") is False
    adr.write_text(ADR_HEAD + "Status: Accepted\nApproved by: both (`_adr_accepted`)\nExcluded markets: SA\n\n## Context\n",
                   encoding="utf-8")
    assert p._adr_accepted(adr, "SA") is True  # ADR-0104's real header has a backtick: only `[` and `$` refuse here


@pytest.mark.parametrize("raw", ("[^1]: a", "x [^note] y", "$$", "a $$ b"))
def test_footnotes_and_display_math_are_ambiguous_hiding(raw):
    assert _hiding(raw) is True


def test_plain_records_in_lists_and_bold_still_count(tmp_path):
    dec = _dec(tmp_path, "- " + TAG + "\n- Reason: plain words, *emphasis* and _more_.")
    for log in ("- first\n- " + LOGLINE, "Notes, plain.\n" + LOGLINE + "More plain words.\n", "## Heading\n\n" + LOGLINE):
        assert p.tag_change_problems(_ch(), [log], dec) == [], log


def test_no_real_log_or_adr_record_line_sits_in_a_paragraph_that_is_not_plain():
    for f in sorted(list(p.DECISIONS.glob("ADR-*.md")) + list((p.ROOT / "docs" / "log").glob("*.md"))):
        lines = p._live_text(f.read_text(encoding="utf-8")).split("\n")
        for i, l in enumerate(lines):
            if re.match(r"(?:[-*] )?(?:Market tag change|Market tag):", l):  # none today: vacuous until one lands
                assert p._plain_paragraph(lines, i), f"{f.name}:{i + 1}"
            if f.parent == p.DECISIONS and p.STATUS_LINE.match(l):
                assert not p._bracket_above(lines, i), f"{f.name}:{i + 1}"


def test_the_real_adr_0104_header_can_still_cover_a_tag_change(tmp_path):
    """ADR-0104's real header holds backticks in the status paragraph; a cited ADR with that header still covers.
    Header only: its real body has `<codes>` after links, which _has_html refuses (as it did before this change)."""
    src = next(p.DECISIONS.glob("ADR-0104-*.md")).read_text(encoding="utf-8").split("## ")[0]
    dec = tmp_path / "decisions"
    dec.mkdir()
    (dec / "ADR-0003-x.md").write_text(src + TAG + "\n\n## Context\n", encoding="utf-8")
    assert p.tag_change_problems(_ch(), [LOGLINE], dec) == []


# ---- GOV-088 (a): checked record of excluded markets --------------------------------------------------------------------
REC_CRIT = {"SA": "ADR-0076 item 2", "AE": "ADR-0076 item 2"}


def _rec_setup(tmp_path, crit=None, entries=None, adr_hash="auto", approved="Eldon and the partner (sayegh9)",
               approver="eldon, partner", rec_hash="auto", approved_line="eldon, partner"):
    """Criteria, record and one ADR-0076 that excludes SA and AE; 'auto' fills in the true hash. The ADR header has
    the ADR-0104 shape (backticks in its first paragraph) and the two record lines in a plain paragraph of their own."""
    crit = REC_CRIT if crit is None else crit
    h = p.excluded_markets_hash(crit)
    dec = tmp_path / "decisions"
    dec.mkdir(exist_ok=True)
    line = "" if adr_hash is None else "Excluded markets hash: sha256:%s\n" % (h if adr_hash == "auto" else adr_hash)
    appr = "" if approved_line is None else "Excluded markets approved by: %s\n" % approved_line
    (dec / "ADR-0076-x.md").write_text("# ADR\n\nStatus: Accepted\nApproved by: %s (`_adr_accepted`)\n"
                                       "Excluded markets: SA, AE\n\n%s%s\n## Context\n" % (approved, appr, line),
                                       encoding="utf-8")
    c = tmp_path / "c.json"
    c.write_text(json.dumps({"phases": {}, "excluded_markets": crit}), encoding="utf-8")
    if entries is None:
        entries = [{"market": m, "adr": "ADR-0076", "approver": approver,
                    "excluded_markets_sha256": h if rec_hash == "auto" else rec_hash} for m in sorted(crit)]
    r = tmp_path / "record.json"
    r.write_text(json.dumps({"entries": entries}), encoding="utf-8")
    return c, r, dec


def test_the_exclusion_hash_is_sha256_of_the_canonical_json():
    import hashlib
    want = hashlib.sha256(b'{"AE":"x","SA":"y"}').hexdigest()
    assert p.excluded_markets_hash({"SA": "y", "AE": "x"}) == want
    assert p.excluded_markets_hash({"SA": "y", "AE": "x "}) != want


def test_a_matching_exclusion_record_has_no_problems(tmp_path):
    c, r, dec = _rec_setup(tmp_path)
    assert p.exclusion_record_problems(c, r, dec) == []


def test_no_exclusions_and_an_empty_record_have_no_problems(tmp_path):
    c, r, dec = _rec_setup(tmp_path, crit={}, entries=[])
    assert p.exclusion_record_problems(c, r, dec) == []


@pytest.mark.parametrize("case", ("missing", "bad json", "not object", "no entries", "entry not object", "extra key"))
def test_an_unreadable_or_malformed_record_fails_closed(tmp_path, case):
    c, r, dec = _rec_setup(tmp_path)
    good = json.loads(r.read_text())
    if case == "missing":
        r.unlink()
    elif case == "bad json":
        r.write_bytes(b'{"entries": [\xff')
    elif case == "not object":
        r.write_text("[]")
    elif case == "no entries":
        r.write_text("{}")
    elif case == "entry not object":
        r.write_text(json.dumps({"entries": ["SA"]}))
    else:
        good["entries"][0]["note"] = "x"
        r.write_text(json.dumps(good))
    assert p.exclusion_record_problems(c, r, dec)


def test_each_excluded_market_needs_exactly_one_entry_and_no_more(tmp_path):
    c, r, dec = _rec_setup(tmp_path)
    entries = json.loads(r.read_text())["entries"]
    for bad in (entries[:1], entries + entries[:1], entries + [dict(entries[0], market="EG")]):
        r.write_text(json.dumps({"entries": bad}))
        assert p.exclusion_record_problems(c, r, dec), bad


def test_an_entry_must_cite_the_adr_the_criteria_cite(tmp_path):
    c, r, dec = _rec_setup(tmp_path)
    (dec / "ADR-0077-y.md").write_text((dec / "ADR-0076-x.md").read_text())
    entries = json.loads(r.read_text())["entries"]
    for adr in ("ADR-0077", "ADR-0076 item 2", "", None):
        r.write_text(json.dumps({"entries": [dict(entries[0], adr=adr), entries[1]]}))
        out = p.exclusion_record_problems(c, r, dec)
        assert out and any("AE" in o or "SA" in o for o in out), adr


def test_the_cited_adr_must_be_accepted_and_exclude_the_market(tmp_path):
    c, r, dec = _rec_setup(tmp_path)
    adr = dec / "ADR-0076-x.md"
    t = adr.read_text()
    for bad in (t.replace("Status: Accepted", "Status: Proposed"), t.replace("Excluded markets: SA, AE", "Excluded markets: SA")):
        adr.write_text(bad)
        assert p.exclusion_record_problems(c, r, dec), bad
    adr.write_text(t)
    (dec / "ADR-0076-twin.md").write_text(t)
    assert p.exclusion_record_problems(c, r, dec)  # two files under one number


@pytest.mark.parametrize("approver,line", (("", "eldon, partner"), ("eldon", "eldon, partner"),
                                           ("eldon, partner", "eldon"), ("eldon, sam", "eldon, sam"),
                                           (None, "eldon, partner"), ("eldon, partner, eldon", "eldon, partner"),
                                           ("eldon, partner", "eldon, partner, eldon"),
                                           ("eldon, partner", "eldon, partner (pending)"),
                                           ("eldon, partner", "eldon; partner has not approved"),
                                           ("eldon, partner", "Eldon, the partner"), ("eldon, partner", None)))
def test_the_approver_must_be_both_founders_on_the_structured_line(tmp_path, approver, line):
    """Review of #757, Medium 1: the approver is one exact header line naming both founders, not a word match."""
    c, r, dec = _rec_setup(tmp_path, approver=approver, approved_line=line)
    assert p.exclusion_record_problems(c, r, dec)


@pytest.mark.parametrize("approved", ("Eldon 2026-12-08; the partner has NOT approved", "Eldon (pending partner)"))
def test_negated_approved_by_text_without_the_structured_line_fails(tmp_path, approved):
    """Review of #757, Medium 1 probes: a word match accepted these; with no structured line they fail."""
    c, r, dec = _rec_setup(tmp_path, approved=approved, approved_line=None)
    assert any("approved by" in o for o in p.exclusion_record_problems(c, r, dec))


def test_founder_order_on_the_structured_line_does_not_matter(tmp_path):
    c, r, dec = _rec_setup(tmp_path, approver="partner, eldon", approved_line="partner, eldon")
    assert p.exclusion_record_problems(c, r, dec) == []
    (tmp_path / "x").mkdir()
    c, r, dec = _rec_setup(tmp_path / "x", approved_line="partner,eldon")
    assert p.exclusion_record_problems(c, r, dec) == []


@pytest.mark.parametrize("line", ("```\n{l}\n```\n", "~~~\n{l}\n~~~\n", "<!-- {l} -->\n", "{l}\n{l}\n", "`x`\n{l}\n",
                                  "> {l}\n", "    {l}\n", '[x]: /u "\n{l}\n"\n', "$\n{l}\n$\n"))
def test_the_approver_line_counts_once_in_live_plain_header_text_only(tmp_path, line):
    """Review of #757, Low 4 and 6: a fenced, commented, duplicated, quoted or non-plain approver line does not count,
    nor one in the ADR-0104 header paragraph that holds backticks."""
    c, r, dec = _rec_setup(tmp_path, approved_line=None)
    adr = dec / "ADR-0076-x.md"
    l = "Excluded markets approved by: eldon, partner"
    adr.write_text(adr.read_text().replace("## Context\n", line.format(l=l) + "\n## Context\n"))
    assert p.exclusion_record_problems(c, r, dec)


def test_a_fenced_approver_line_next_to_a_live_one_refuses_the_record(tmp_path):
    c, r, dec = _rec_setup(tmp_path)
    adr = dec / "ADR-0076-x.md"
    adr.write_text(adr.read_text().replace("## Context\n", "```\nExcluded markets approved by: eldon, partner\n```\n\n## Context\n"))
    assert p.exclusion_record_problems(c, r, dec)


def test_the_approver_line_in_the_adr_0104_header_paragraph_is_refused(tmp_path):
    """Low 6: appended to a header block that holds backticks, the record lines are not in plain text."""
    c, r, dec = _rec_setup(tmp_path, approved_line=None, adr_hash=None)
    adr = dec / "ADR-0076-x.md"
    h = p.excluded_markets_hash(REC_CRIT)
    adr.write_text(adr.read_text().replace("Excluded markets: SA, AE\n", "Excluded markets: SA, AE\nExcluded markets approved by: "
                                           "eldon, partner\nExcluded markets hash: sha256:%s\n" % h))
    assert p.exclusion_record_problems(c, r, dec)


def test_the_approver_line_only_in_the_body_does_not_count(tmp_path):
    c, r, dec = _rec_setup(tmp_path, approved_line=None)
    adr = dec / "ADR-0076-x.md"
    adr.write_text(adr.read_text() + "\nExcluded markets approved by: eldon, partner\n")
    assert p.exclusion_record_problems(c, r, dec)


@pytest.mark.parametrize("wrap", ("```\nApproved by: Eldon and the partner\n```\n", "<!-- Approved by: Eldon -->\n"))
def test_an_approved_by_line_only_in_a_fence_or_comment_does_not_accept_an_adr(tmp_path, wrap):
    """Review of #757, Low 4: `_adr_accepted` reads the Approved by line from live text too."""
    f = tmp_path / "ADR-0099-x.md"
    f.write_text("# ADR\n\nStatus: Accepted\n%sExcluded markets: SA\n\n## Context\n" % wrap, encoding="utf-8")
    assert not p._adr_accepted(f)
    assert not p._adr_accepted(f, "SA")
    f.write_text("# ADR\n\nStatus: Accepted\nApproved by: Eldon and the partner\nExcluded markets: SA\n\n## Context\n")
    assert p._adr_accepted(f, "SA")


def test_a_hash_mismatch_anywhere_fails_closed(tmp_path):
    c, r, dec = _rec_setup(tmp_path, rec_hash=None)
    assert any("no excluded_markets hash" in o for o in p.exclusion_record_problems(c, r, dec))
    for kw in ({"rec_hash": "0" * 64}, {"adr_hash": "0" * 64}, {"adr_hash": None}, {"rec_hash": "A" * 64}):
        d = tmp_path / str(len(list(tmp_path.iterdir())))
        d.mkdir()
        c, r, dec = _rec_setup(d, **kw)
        assert p.exclusion_record_problems(c, r, dec), kw
    # the criteria change after the founders recorded the hash: record and ADR still match each other, not the file
    c.write_text(json.dumps({"phases": {}, "excluded_markets": dict(REC_CRIT, SA="ADR-0076 item 3")}))
    assert any("hash" in o for o in p.exclusion_record_problems(c, r, dec))


@pytest.mark.parametrize("line", ("```\nExcluded markets hash: sha256:{h}\n```\n", "<!-- Excluded markets hash: sha256:{h} -->\n",
                                  "Excluded markets hash: sha256:{h}\nExcluded markets hash: sha256:{h}\n"))
def test_the_adr_hash_line_counts_once_in_live_header_text_only(tmp_path, line):
    c, r, dec = _rec_setup(tmp_path, adr_hash=None)
    adr = dec / "ADR-0076-x.md"
    h = p.excluded_markets_hash(REC_CRIT)
    adr.write_text(adr.read_text().replace("## Context\n", line.format(h=h) + "\n## Context\n"))
    assert p.exclusion_record_problems(c, r, dec)
    adr.write_text(adr.read_text().split("## Context")[0] + "## Context\nExcluded markets hash: sha256:%s\n" % h)
    assert p.exclusion_record_problems(c, r, dec)  # only in the body


def test_main_drops_every_exclusion_when_the_record_does_not_match(tmp_path, monkeypatch, capsys):
    (tmp_path / "x").mkdir()
    c, r, dec = _rec_setup(tmp_path / "x", rec_hash="0" * 64)
    log = tmp_path / "exit.md"
    log.write_text(HEAD.replace("1A", "G1") + "- G1-1: PASS sandbox ok\nReviewed by: partner (codex-5)\n")
    r_ = [{"ID": "CMP-004", "Status": "todo", "Gate": "G1", "Item": "ZATCA; Market release: SA.", "Depends": "-"}]
    crit = json.loads(c.read_text())
    crit["phases"] = {"G1": {"gate": "G1", "evidence": [{"id": "G1-1", "text": "t"}]}}
    c.write_text(json.dumps(crit))
    monkeypatch.setattr(p, "CRITERIA", c)
    monkeypatch.setattr(p, "DECISIONS", dec)
    monkeypatch.setattr(p, "EXCLUSION_RECORD", r)
    monkeypatch.setattr(p, "parse_plan", lambda: (r_, []))
    monkeypatch.setattr(p, "log_files", lambda: [log])
    monkeypatch.setattr(sys, "argv", ["phase_exit_check.py", "--phase", "G1", "--skip-run"])
    assert p.main() == 1
    out = capsys.readouterr().out
    assert "skipped market-release rows" not in out
    assert "plan row CMP-004 (gate G1) is todo, must be done" in out
    assert "hash" in out
    rec = json.loads(r.read_text())
    for e in rec["entries"]:
        e["excluded_markets_sha256"] = p.excluded_markets_hash(REC_CRIT)
    r.write_text(json.dumps(rec))
    assert p.main() == 2
    assert "skipped market-release rows (market excluded): CMP-004" in capsys.readouterr().out


def test_exclusion_hash_cli_prints_the_hash_of_the_criteria(tmp_path, monkeypatch, capsys):
    c, r, dec = _rec_setup(tmp_path)
    monkeypatch.setattr(p, "CRITERIA", c)
    monkeypatch.setattr(sys, "argv", ["phase_exit_check.py", "--exclusion-hash"])
    assert p.main() == 0
    assert capsys.readouterr().out.strip() == "sha256:" + p.excluded_markets_hash(REC_CRIT)


@pytest.mark.parametrize("case", ("missing", "bad json", "not object", "no key", "list value", "undecodable"))
def test_exclusion_hash_cli_fails_when_the_criteria_cannot_be_read(tmp_path, monkeypatch, capsys, case):
    """Review of #757, Low 9: never print the hash of an empty object for a file it could not read."""
    c = tmp_path / "c.json"
    body = {"missing": None, "bad json": b"{", "not object": b"[]", "no key": b'{"phases": {}}',
            "list value": b'{"excluded_markets": []}', "undecodable": b'{"excluded_markets": {"SA": "\xff"}}'}[case]
    if body is not None:
        c.write_bytes(body)
    monkeypatch.setattr(p, "CRITERIA", c)
    monkeypatch.setattr(sys, "argv", ["phase_exit_check.py", "--exclusion-hash"])
    assert p.main() == 1
    out = capsys.readouterr().out
    assert "sha256:" not in out and "FAIL" in out


def test_main_drops_every_exclusion_without_the_approver_line(tmp_path, monkeypatch, capsys):
    (tmp_path / "x").mkdir()
    c, r, dec = _rec_setup(tmp_path / "x", approved_line=None)
    log = tmp_path / "exit.md"
    log.write_text(HEAD.replace("1A", "G1") + "- G1-1: PASS sandbox ok\nReviewed by: partner (codex-5)\n")
    r_ = [{"ID": "CMP-004", "Status": "todo", "Gate": "G1", "Item": "ZATCA; Market release: SA.", "Depends": "-"}]
    crit = json.loads(c.read_text())
    crit["phases"] = {"G1": {"gate": "G1", "evidence": [{"id": "G1-1", "text": "t"}]}}
    c.write_text(json.dumps(crit))
    for k, v in (("CRITERIA", c), ("DECISIONS", dec), ("EXCLUSION_RECORD", r)):
        monkeypatch.setattr(p, k, v)
    monkeypatch.setattr(p, "parse_plan", lambda: (r_, []))
    monkeypatch.setattr(p, "log_files", lambda: [log])
    monkeypatch.setattr(sys, "argv", ["phase_exit_check.py", "--phase", "G1", "--skip-run"])
    assert p.main() == 1
    out = capsys.readouterr().out
    assert "skipped market-release rows" not in out and "plan row CMP-004 (gate G1) is todo, must be done" in out
    assert "Excluded markets approved by" in out


def test_the_real_record_lists_every_real_excluded_market_once():
    """The committed record names each real excluded market once with the ADR the criteria cite. Its hash and the
    founders' hash line are a founder action (GOV-088), so the real check may fail today; this only pins the shape."""
    raw = p._raw_excluded_markets(p.CRITERIA)
    rec = json.loads(p.EXCLUSION_RECORD.read_text(encoding="utf-8"))
    assert sorted(e["market"] for e in rec["entries"]) == sorted(raw)
    for e in rec["entries"]:
        assert e["adr"] == p.ADR_REF.search(raw[e["market"]]).group(0)


def test_tag_guard_main_prints_the_base_on_failure_too(monkeypatch, capsys):
    monkeypatch.setattr(p, "run", lambda cmd: (0, "c" * 40))
    monkeypatch.setattr(p, "tag_guard", lambda base, draft=False: ["plan row X changed"])
    assert p.tag_guard_main(None) == 1
    out = capsys.readouterr().out
    assert "FAIL  plan row X changed" in out and "c" * 40 in out


@pytest.mark.parametrize("wrap", ('[x]: /u "\n{line}\n"\n', '[x](/u "t\n{line}\n")\n', "`old:\n{line}\n`\n", "$\n{line}\n$\n",
                                  "> ```\n{line}\n", " {line}\n"))
def test_a_hash_line_the_reader_may_not_see_does_not_count(tmp_path, wrap):
    """Security review of #GOV-088 (a), Medium 1: the hash line counts only at column 0 in a paragraph of plain text."""
    c, r, dec = _rec_setup(tmp_path, adr_hash=None)
    adr = dec / "ADR-0076-x.md"
    line = "Excluded markets hash: sha256:" + p.excluded_markets_hash(REC_CRIT)
    adr.write_text(adr.read_text().replace("## Context\n", wrap.format(line=line) + "\n## Context\n"))
    assert p.exclusion_record_problems(c, r, dec)


def test_a_criteria_value_that_cannot_be_encoded_is_a_problem_not_a_crash(tmp_path):
    c, r, dec = _rec_setup(tmp_path)
    c.write_text('{"phases": {}, "excluded_markets": {"SA": "ADR-0076 \\ud800", "AE": "ADR-0076"}}')
    assert p.exclusion_record_problems(c, r, dec)


@pytest.mark.parametrize("para", ("{a}\n(pending: the partner has NOT approved)\n{h}\n",
                                  "The following line is false, partner has not approved.\n{a}\n{h}\n",
                                  "~~withdrawn\n{a}\n{h}\nwithdrawn~~\n", "{a}\n{h}\nnot yet\n"))
def test_the_record_lines_need_a_paragraph_of_their_own(tmp_path, para):
    """Security review of the #757 fix, Medium: other words in the record paragraph render on the same line."""
    c, r, dec = _rec_setup(tmp_path, approved_line=None, adr_hash=None)
    adr = dec / "ADR-0076-x.md"
    a = "Excluded markets approved by: eldon, partner"
    h = "Excluded markets hash: sha256:" + p.excluded_markets_hash(REC_CRIT)
    adr.write_text(adr.read_text().replace("## Context\n", para.format(a=a, h=h) + "\n## Context\n"))
    assert p.exclusion_record_problems(c, r, dec)


def test_the_approver_and_hash_lines_may_sit_in_separate_paragraphs(tmp_path):
    c, r, dec = _rec_setup(tmp_path, approved_line=None, adr_hash=None)
    adr = dec / "ADR-0076-x.md"
    a = "Excluded markets approved by: eldon, partner"
    h = "Excluded markets hash: sha256:" + p.excluded_markets_hash(REC_CRIT)
    adr.write_text(adr.read_text().replace("## Context\n", a + "\n\n" + h + "\n\n## Context\n"))
    assert p.exclusion_record_problems(c, r, dec) == []


@pytest.mark.parametrize("head", ("Rejected draft, not approved\n---\n\n", "# Appendix: proposed text\n\n",
                                  "### Draft\n\n", "Draft\n===\n\n"))
def test_the_record_lines_must_sit_before_any_heading_after_the_title(tmp_path, head):
    """Security review of the #757 fix, Low: a later heading of any form ends the header."""
    c, r, dec = _rec_setup(tmp_path, approved_line=None, adr_hash=None)
    adr = dec / "ADR-0076-x.md"
    a = "Excluded markets approved by: eldon, partner"
    h = "Excluded markets hash: sha256:" + p.excluded_markets_hash(REC_CRIT)
    adr.write_text(adr.read_text().replace("## Context\n", head + a + "\n" + h + "\n\n## Context\n"))
    assert p.exclusion_record_problems(c, r, dec)


def test_adr_0165_covers_its_tags_only_once_accepted(tmp_path):
    """GOV-088 (c), the passing half: the text of ADR-0165 with `Status: Accepted` lets its tag changes through
    the guard, and the same text as `Proposed` does not. Made-up rows in a temporary repo; the real record is only read."""
    real = next(p.DECISIONS.glob("ADR-0165-*.md")).read_text(encoding="utf-8")
    root = tmp_path / "repo"
    (root / "docs" / "log").mkdir(parents=True)
    (root / "docs" / "decisions").mkdir()
    plan, adr = root / "docs" / "PLAN.md", root / "docs" / "decisions" / "ADR-0165-x.md"
    sa, ae = ["LEG-026", "CMP-065", "CMP-066", "CMP-067", "CMP-068"], ["DSC-029", "CMP-046"]
    grown = {"CMP-016": "SA", "CMP-012": "AE", "CMP-014": "AE"}  # already tagged, work moved in
    row = "| %s | made-up work%s | Legal | G2 | - | eldon | todo |\n"
    old = {**{i: "" for i in sa + ae}, "LEG-011": "; Market release: SA",
           **{i: f"; Market release: {m}" for i, m in grown.items()}}
    new = {**{i: "; Market release: SA" for i in sa}, **{i: "; Market release: AE" for i in ae},
           "LEG-011": "; Market release: SA, AE",
           **{i: f" and moved work; Market release: {m}" for i, m in grown.items()}}
    plan.write_text(PLAN_HEAD + "".join(row % kv for kv in old.items()))
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    _git(root, "tag", "base")
    plan.write_text(PLAN_HEAD + "".join(row % kv for kv in new.items()))
    (root / "docs" / "log" / "2026-12-25-eldon-x.md").write_text(
        "Market tag change: %s (ADR-0165)\n" % ", ".join(new))
    for status, refused in (("Proposed", len(new)), ("Accepted", 0)):
        adr.write_text(re.sub(r"(?m)^Status:.*$", "Status: " + status, real), encoding="utf-8")
        _git(root, "add", "-A")
        _git(root, "commit", "-q", "-m", status)
        assert len(p.tag_guard("base", root)) == refused, status


# GOV-088 (ADR-0165): work moved between rows. Deleting one of these phrases drops a duty without any tag changing.
# Whoever merges a rewrite of the DSC-026 or DSC-034 cell keeps all of these.
REFUSAL = ["fail closed and with a test", "a marketing message to a recipient in Saudi Arabia or the UAE",
           "or whose country cannot be established", "until LEG-011 holds the consent answer",
           "no real send happens before this refusal is built"]
MOVED_DUTIES = {
    "ERP-025": ["for Egypt and Qatar, every issued invoice and credit note",
                "is kept unalterable and retrievable for that market's period, with legal hold, and is then destroyed with a log entry"],
    "ERP-041": ["booked to customer advances", "to supplier advances", "go-live blocked unless it is zero",
                "stays Q-514 (a)", "price differences adjust stock", "approval limit for stock adjustments",
                "higher precision", "the final invoice deducts it", "this row is not done, before an accountant confirms",
                "a test for an already-sold receipt is required", "the parts from CMP-066 apply only after the founders adopt",
                "planned as Egypt yes and Qatar no", "the tax and the document on an Egyptian advance are built in this row",
                "before an accountant confirms how much is taxed, how the deposit comes off the final invoice",
                "and the exception for continuous services"],
    "CMP-066": ["advance tax invoice", "the Saudi account for supplier advances is 1170", "into 2230"],
    "CMP-012": ["VAT on a prepayment at the UAE date of supply", "the final invoice deducts it",
                "deterministic code, Tier 3", "applies only after the founders adopt it"],
    "PLT-006": ["a company in Saudi Arabia or the UAE inside any tenant", "until that market is released",
                "refusing too when the company's country cannot be established"],
    "DAT-007": ["is kept for the statutory period of its market"],
    "CMP-048": ["unconfirmed Egypt and Qatar holiday rules"],
    "CMP-014": ["official UAE announced holiday dates"],
    "CMP-016": ["Saudi compensation day", "unconfirmed Saudi holiday rules"],
    "LEG-022": ["marketing consent in Egypt and Qatar", "what a valid revoke (STOP) is", "count as consent"],
    "LEG-011": ["marketing consent in KSA and in the UAE"],
    "DSC-026": REFUSAL,
    "DSC-034": REFUSAL,
}


def test_the_duties_moved_by_adr_0165_stay_in_their_rows():
    items = {r["ID"]: r for r in p.parse_plan()[0]}
    for row_id, phrases in MOVED_DUTIES.items():
        for phrase in phrases:
            assert phrase in items[row_id]["Item"], (row_id, phrase)
    for row_id in ("ERP-041", "CMP-048", "LEG-022", "DSC-026", "DSC-034", "PLT-006", "DAT-007", "ERP-025"):  # they keep holding every market's gate
        assert p.release_markets(items[row_id]) == set(), row_id
    for row_id in ("CMP-066", "CMP-012"):
        assert "ERP-041" in items[row_id]["Depends"].split(","), row_id
    checklists = (p.ROOT / "docs" / "compliance" / "real-data-and-live-posting-checklists.md").read_text(encoding="utf-8")
    for row_id in ("SA-RD0", "AE-RD0"):  # a pilot with real data waits for the market release
        assert f"| {row_id} |" in checklists, row_id

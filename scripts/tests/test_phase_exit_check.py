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
    r = [{"ID": "INF-001", "Status": "done", "Gate": "G1", "Item": "x", "Depends": "CMP-055"},
         {"ID": "CMP-055", "Status": "todo", "Gate": "G0", "Item": "y; Market release: SA.", "Depends": "-"}]
    out = p.plan_rows_problems(r, [], gate="G1", excluded={"SA": "ADR-0076"})
    assert any("depends on market-release row CMP-055" in o for o in out)


def test_a_market_release_phase_needs_every_row_tagged_with_it():
    r = [{"ID": "CMP-004", "Status": "done", "Gate": "G1", "Item": "a; Market release: SA."},
         {"ID": "CMP-011", "Status": "todo", "Gate": "G3", "Item": "b; Market release: AE."},
         {"ID": "CMP-057", "Status": "todo", "Gate": "G3", "Item": "c; Market release: SA, AE."}]
    sa = p.plan_rows_problems(r, [], market="SA")
    assert len(sa) == 1 and "CMP-057" in sa[0]
    assert len(p.plan_rows_problems(r, [], market="AE")) == 2


def test_excluded_markets_come_from_the_criteria_file(tmp_path):
    f = tmp_path / "c.json"
    f.write_text('{"phases": {}, "excluded_markets": {"SA": "ADR-0076 item 2"}}')
    assert p.load_excluded_markets(f) == {"SA": "ADR-0076 item 2"}
    assert p.load_excluded_markets(tmp_path / "none.json") == {}


def test_the_market_tag_must_end_the_item_and_name_whole_codes():
    def mk(item):
        return p.release_markets({"Item": item})
    assert mk("x; Market release: SA, AE.") == {"SA", "AE"}
    assert mk("Egypt work; see Market release: SA rows later") == set()
    assert mk("Market release: SAUDI") == set()


def test_an_excluded_market_without_an_adr_is_ignored_and_reported(tmp_path):
    f = tmp_path / "c.json"
    for body in ('{"SA": ""}', '["SA"]', '{"SA": "no reference"}'):
        f.write_text('{"phases": {}, "excluded_markets": %s}' % body)
        assert p.load_excluded_markets(f) == {}
        assert p.excluded_market_problems(f)
    f.write_text('{"phases": {}, "excluded_markets": {"SA": "ADR-0076 item 2"}}')
    assert p.excluded_market_problems(f) == []


def test_an_excluded_market_needs_a_known_code_and_an_existing_adr_file(tmp_path):
    dec = tmp_path / "decisions"
    dec.mkdir()
    (dec / "ADR-0076-phase-1-module-scope.md").write_text("x")
    f = tmp_path / "c.json"
    f.write_text('{"phases": {}, "excluded_markets": {"SA": "ADR-0076 item 2", "KW": "ADR-0076", "AE": "ADR-0999"}}')
    assert p.load_excluded_markets(f, dec) == {"SA": "ADR-0076 item 2"}
    out = p.excluded_market_problems(f, dec)
    assert len(out) == 2
    assert any("KW is not one of SA, AE, EG, QA" in o for o in out)
    assert any("AE cites ADR-0999, which has no file" in o for o in out)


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
    (dec / "ADR-0076-phase-1-module-scope.md").write_text("x")
    crit = tmp_path / "criteria.json"
    log = tmp_path / "exit.md"
    log.write_text(HEAD.replace("1A", "G1") + "- G1-1: PASS sandbox ok\nReviewed by: partner (codex-5)\n")
    r = [{"ID": "CMP-001", "Status": "done", "Gate": "G1", "Item": "x", "Depends": "-"},
         {"ID": "CMP-004", "Status": "todo", "Gate": "G1", "Item": "ZATCA; Market release: SA.", "Depends": "-"}]
    monkeypatch.setattr(p, "CRITERIA", crit)
    monkeypatch.setattr(p, "DECISIONS", dec)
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

import pytest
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
           "CMP-049", "CMP-071", "CMP-056", "CMP-057", "CMP-058", "PLT-055"},
    "AE": {"CMP-011", "CMP-012", "CMP-014", "CMP-060", "CMP-061"},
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


def test_status_only_in_the_body_or_a_missing_approved_by_is_not_accepted(tmp_path):
    adr = tmp_path / "ADR-0076-x.md"
    adr.write_text("# ADR\nApproved by: both\n\n## Context\nStatus: Accepted\n", encoding="utf-8")
    assert p._adr_accepted(adr) is False
    adr.write_text("# ADR\n\nStatus: Accepted\n\n## Context\nApproved by: both founders\n", encoding="utf-8")
    assert p._adr_accepted(adr) is False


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


def test_the_real_sa_ae_exclusion_binds_to_adr_0104(tmp_path):
    """Both real entries cite ADR-0104, and its real header excludes SA and AE once it is Accepted (whatever its
    status today, so accepting it does not turn this test red); a Proposed copy excludes nothing."""
    raw = p._raw_excluded_markets(p.CRITERIA)
    assert all(str(raw[m]).startswith("ADR-0104") for m in ("SA", "AE")), raw
    src = next(p.DECISIONS.glob("ADR-0104-*.md")).read_text(encoding="utf-8")
    status = next(l for l in src.splitlines() if l.startswith("Status:"))
    for name, value, expect in (("acc", "Status: Accepted", True), ("prop", "Status: Proposed", False)):
        dec = tmp_path / name
        dec.mkdir()
        (dec / "ADR-0104-x.md").write_text(src.replace(status, value), encoding="utf-8")
        assert ({"SA", "AE"} <= set(p.load_excluded_markets(p.CRITERIA, dec))) is expect

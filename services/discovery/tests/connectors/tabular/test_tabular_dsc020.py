"""DSC-020: Q-111 hidden-row stat counts ranges, Q-137 row, column and conditional-format hiding.
Synthetic data only."""
import pytest

from test_tabular_security import BASE, cell, facing_text, fields, hidden_case, run, sheet_xml, styles_xml
from xlsx_builder import build

FONTS = ('<fonts count="2"><font><sz val="11"/></font><font><sz val="11"/><color rgb="FFFFFFFF"/></font></fonts>')
XFS = '<xf numFmtId="0" fontId="0" fillId="0"/><xf numFmtId="0" fontId="1" fillId="0"/>'
BLANK_FMT = '<numFmts count="1"><numFmt numFmtId="170" formatCode=";;;"/></numFmts>'


def test_q111_stat_is_named_for_ranges_and_counts_ranges():
    sheets = [{"name": "S", "rows": [[str(i)] for i in range(8)], "hidden_rows": {2, 3, 4, 7}}]
    out, _ = run(build(sheets))
    assert out["stats"]["hidden_row_ranges"] == 2  # 2-4 and 7
    assert "hidden_rows" not in out["stats"]


def test_q111_hidden_sheet_name_masked_in_entity_names_and_issue_details():
    sheets = [{"name": "Open", "rows": [["a"]]}, {"name": "Secret payroll", "rows": [["b"]], "state": "veryHidden",
                                                  "hidden_rows": {1}}]
    out, _ = run(build(sheets))
    assert "Secret payroll" not in facing_text(out)
    assert all("Secret payroll" not in i["detail"] for i in out["issues"])


def test_q137_row_level_style_hides_every_cell_in_the_row():
    st = styles_xml(fonts=FONTS, xfs=XFS)
    sheet = sheet_xml('<row r="1">' + cell("A1", "shown", 0) + '</row>'
                      '<row r="2" s="1" customFormat="1">' + cell("A2", "row hidden text") + cell("B2", "more") + '</row>')
    f, out = hidden_case(sheet, st)
    assert f["s1!A1"]["model_facing"] is True
    assert f["s1!A2"]["hidden_reason"] == "font_hidden" and f["s1!B2"]["hidden_reason"] == "font_hidden"
    assert "row hidden text" not in facing_text(out)


def test_q137_row_style_without_customformat_is_ignored_like_the_application_does():
    st = styles_xml(fonts=FONTS, xfs=XFS)
    f, _ = hidden_case(sheet_xml('<row r="1" s="1">' + cell("A1", "visible", 0) + '</row>'), st)
    assert f["s1!A1"]["model_facing"] is True


def test_q137_column_level_style_hides_cells_in_the_column():
    st = styles_xml(numfmts=BLANK_FMT, xfs='<xf numFmtId="0"/><xf numFmtId="170"/>')
    sheet = sheet_xml('<row r="1">' + cell("A1", "ok", 0) + cell("B1", "col hidden text") + '</row>',
                      cols='<cols><col min="2" max="2" width="9" style="1"/></cols>')
    f, out = hidden_case(sheet, st)
    assert f["s1!A1"]["model_facing"] is True
    assert f["s1!B1"]["hidden_reason"] == "format_hidden" and "col hidden text" not in facing_text(out)


def test_q137_conditional_format_that_hides_text_flags_the_range():
    st = styles_xml(fonts=FONTS, xfs=XFS).replace(
        "</styleSheet>", '<dxfs count="2"><dxf><font><color rgb="FFFFFFFF"/></font></dxf>'
                         '<dxf><font><b/></font></dxf></dxfs></styleSheet>')
    sheet = sheet_xml('<row r="1">' + cell("A1", "plain", 0) + cell("B1", "cf hidden text", 0) + cell("C1", "bold", 0)
                      + '</row><row r="2">' + cell("B2", "cf hidden two", 0) + '</row>',
                      cols_after='<conditionalFormatting sqref="B1:B2"><cfRule type="expression" dxfId="0" priority="1">'
                                 '<formula>TRUE</formula></cfRule></conditionalFormatting>'
                                 '<conditionalFormatting sqref="C1"><cfRule type="expression" dxfId="1" priority="2">'
                                 '<formula>TRUE</formula></cfRule></conditionalFormatting>')
    f, out = hidden_case(sheet, st)
    assert f["s1!B1"]["hidden_reason"] == "conditional_format_hidden" == f["s1!B2"]["hidden_reason"]
    assert f["s1!A1"]["model_facing"] is True and f["s1!C1"]["model_facing"] is True
    assert "cf hidden" not in facing_text(out)
    assert out["stats"]["hidden_cells"] == 2


def test_q137_conditional_format_with_blank_number_format_or_tiny_font_hides():
    st = styles_xml(xfs='<xf numFmtId="0"/>').replace(
        "</styleSheet>", '<dxfs count="2"><dxf><numFmt numFmtId="170" formatCode=";;;"/></dxf>'
                         '<dxf><font><sz val="1"/></font></dxf></dxfs></styleSheet>')
    sheet = sheet_xml('<row r="1">' + cell("A1", "blank fmt", 0) + cell("B1", "tiny", 0) + '</row>',
                      cols_after='<conditionalFormatting sqref="A1"><cfRule type="expression" dxfId="0" priority="1"/>'
                                 '</conditionalFormatting><conditionalFormatting sqref="B1 B3">'
                                 '<cfRule type="expression" dxfId="1" priority="2"/></conditionalFormatting>')
    f, _ = hidden_case(sheet, st)
    assert f["s1!A1"]["hidden_reason"] == "conditional_format_hidden" == f["s1!B1"]["hidden_reason"]


def test_q137_hostile_sqref_is_ignored_not_fatal():
    st = styles_xml(fonts=FONTS, xfs=XFS).replace(
        "</styleSheet>", '<dxfs count="1"><dxf><font><color rgb="FFFFFFFF"/></font></dxf></dxfs></styleSheet>')
    sheet = sheet_xml('<row r="1">' + cell("A1", "v", 0) + '</row>',
                      cols_after='<conditionalFormatting sqref="A1:ZZZ9999999 !! 1:1048576"><cfRule dxfId="0" priority="1"/>'
                                 '</conditionalFormatting>')
    out, _ = run(build(BASE, extra={"xl/worksheets/sheet1.xml": sheet, "xl/styles.xml": st}))
    assert out["ok"]
    assert next(f for f in fields(out) if f["source"]["path"] == "s1!A1")["hidden_reason"] == "conditional_format_hidden"


# ---- review of #464 (Sam), findings 7 and 8 ----
HIDE_DXF = '<dxfs count="1"><dxf><font><color rgb="FFFFFFFF"/></font></dxf></dxfs></styleSheet>'


def _cf(sqref):
    return ('<conditionalFormatting sqref="' + sqref + '"><cfRule type="expression" dxfId="0" priority="1"/>'
            '</conditionalFormatting>')


def _cf_case(sqref, dxfs=HIDE_DXF):
    st = styles_xml(fonts=FONTS, xfs=XFS).replace("</styleSheet>", dxfs)
    sheet = sheet_xml('<row r="1">' + cell("A1", "top", 0) + cell("C5", "deep", 0) + '</row>', cols_after=_cf(sqref))
    f, out = hidden_case(sheet, st)
    return f, out


@pytest.mark.parametrize("sqref", ["1:1048576", "A:XFD", "$A$1:$D$9", "A:A C:C"])
def test_review464_whole_row_column_and_anchored_refs_hide(sqref):
    f, out = _cf_case(sqref)
    assert f["s1!A1"]["hidden_reason"] == f["s1!C5"]["hidden_reason"] == "conditional_format_hidden"
    assert "top" not in facing_text(out) and "deep" not in facing_text(out)


def test_review464_whole_column_hides_its_cells():
    f, _ = _cf_case("A:A")
    assert f["s1!A1"]["hidden_reason"] == "conditional_format_hidden" and f["s1!C5"]["model_facing"] is True


def test_review464_sqref_past_the_token_cap_hides_the_whole_sheet():
    many = " ".join(f"Z{i}" for i in range(1, 1500)) + " A1"  # the real target sits after the cap
    f, out = _cf_case(many)
    assert f["s1!A1"]["hidden_reason"] == "conditional_format_hidden"
    assert "top" not in facing_text(out)


def test_review464_unreadable_sqref_token_hides_the_whole_sheet():
    f, _ = _cf_case("A1:B !! C5")
    assert f["s1!A1"]["hidden_reason"] == f["s1!C5"]["hidden_reason"] == "conditional_format_hidden"


def test_review464_white_text_with_a_none_pattern_fill_still_hides():
    # a dark colour under patternType="none" paints nothing, so white text is still invisible
    dx = ('<dxfs count="1"><dxf><font><color rgb="FFFFFFFF"/></font><fill><patternFill patternType="none">'
          '<bgColor rgb="FF000000"/></patternFill></fill></dxf></dxfs></styleSheet>')
    f, _ = _cf_case("A1", dx)
    assert f["s1!A1"]["hidden_reason"] == "conditional_format_hidden"


def test_review464_white_text_on_a_solid_dark_fill_stays_visible():
    dx = ('<dxfs count="1"><dxf><font><color rgb="FFFFFFFF"/></font><fill><patternFill patternType="solid">'
          '<bgColor rgb="FF000000"/></patternFill></fill></dxf></dxfs></styleSheet>')
    f, _ = _cf_case("A1", dx)
    assert f["s1!A1"]["model_facing"] is True


HIDDEN_SHEETS = [{"name": "Open", "rows": [["a"]]}, {"name": "Secret payroll", "rows": [["b"]], "state": "hidden"}]


def test_review464_name_scoped_to_a_hidden_sheet_is_withheld():
    out, _ = run(build(HIDDEN_SHEETS, names=[("LocalName", "'Secret payroll'!$A$1", 1), ("Total", "Open!$A$1", 0)]))
    txt = facing_text(out)
    assert "Secret payroll" not in txt and "Total = Open!$A$1" in txt
    nm = [f for f in fields(out) if f["source"]["path"] == "name:1"][0]
    assert nm["model_facing"] is False and nm["hidden_reason"] == "hidden_sheet"


def test_review464_global_name_mentioning_a_hidden_sheet_title_is_withheld():
    out, _ = run(build(HIDDEN_SHEETS, names=[("Pay", "'Secret payroll'!$B$2:$B$9")]))
    assert "Secret payroll" not in facing_text(out)


def test_review464_name_with_unreadable_local_sheet_id_fails_closed():
    out, _ = run(build(HIDDEN_SHEETS, names=[("Odd", "Open!$A$1", 99)]))
    assert "Open!$A$1" not in facing_text(out)


def test_review464_hidden_sheet_title_with_an_apostrophe_is_matched_in_doubled_form():
    sheets = [{"name": "Open", "rows": [["a"]]}, {"name": "O'Brien pay", "rows": [["b"]], "state": "hidden"}]
    out, _ = run(build(sheets, names=[("Pay", "'O''Brien pay'!$A$1")]))
    assert "Brien" not in facing_text(out)


def test_review464_many_one_cell_rules_are_capped_and_hide_the_whole_sheet():
    # 5,000 separate one-cell rules: past the per-sheet cap the list becomes one whole-sheet range
    rules = "".join(_cf(f"Z{i}") for i in range(1, 5001))
    st = styles_xml(fonts=FONTS, xfs=XFS).replace("</styleSheet>", HIDE_DXF)
    sheet = sheet_xml('<row r="1">' + cell("A1", "top", 0) + cell("C5", "deep", 0) + '</row>', cols_after=rules)
    f, out = hidden_case(sheet, st)
    assert f["s1!A1"]["hidden_reason"] == f["s1!C5"]["hidden_reason"] == "conditional_format_hidden"
    assert "top" not in facing_text(out) and "deep" not in facing_text(out)

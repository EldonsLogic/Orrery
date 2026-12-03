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

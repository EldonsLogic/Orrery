// WEB-024: CSV reader/writer, import mapping and validation, export view model.
import { describe, expect, it } from 'vitest';
import { csvCell, parseCsv, toCsv } from './csv';
import { fixtureData as D } from './fixture/rows';
import { buildExportModel } from './exportModel';
import { autoMap, buildImportPlan, canRunImport, checkCell, checkMapping, errorReportCsv, validValues, validateRows } from './importModel';
import { submitAction } from './submitAction';

const owner = { roleIds: ['owner'] };
const rep = { roleIds: ['sales_rep'] };
const accountant = { roleIds: ['accountant'] };

describe('csv', () => {
  it('reads quotes, doubled quotes, embedded newlines, BOM and CRLF', () => {
    expect(parseCsv('﻿a,b\r\n"x, y","He said ""hi"""\r\n"l1\nl2",z\r\n\r\n').rows).toEqual([['a', 'b'], ['x, y', 'He said "hi"'], ['l1\nl2', 'z']]);
  });
  it('detects semicolon and tab delimiters', () => {
    expect(parseCsv('a;b\n1;2').rows).toEqual([['a', 'b'], ['1', '2']]);
    expect(parseCsv('a\tb\n1\t2').rows[1]).toEqual(['1', '2']);
  });
  it('reports an unterminated quote', () => expect(parseCsv('a,b\n"x,y').error).toBe('unterminatedQuote'));
  it('neutralises spreadsheet formulas but leaves numbers alone', () => {
    expect(csvCell('=SUM(A1)')).toBe("'=SUM(A1)");
    expect(csvCell('@x')).toBe("'@x");
    expect(csvCell('-5.5')).toBe('-5.5');
    expect(toCsv([['a,b', 'c']])).toBe('"a,b",c\r\n');
  });
  it('neutralises a formula sign after a semicolon, a tab or a line break, where another spreadsheet starts a new cell', () => {
    for (const [typed, written] of [
      ['a;=1+1;b', `"a;'=1+1;b"`], ['a; +2', `"a; '+2"`], ['a\t@x', "a\t'@x"], ['a\n-b', `"a\n'-b"`], ['a\r\n=1', `"a\r\n'=1"`], ['\t=1', "'\t'=1"],
      ['12; 13', '"12; 13"'], ['2026-10-01', '2026-10-01'], ['SO-0012; rev-2', '"SO-0012; rev-2"'],
      ['a;"=1+1;x', `"a;""'=1+1;x"`], ['a; " @x', `"a; "" '@x"`], ['a\t""-b', `"a\t""""'-b"`],
    ] as const) {
      expect(csvCell(typed), JSON.stringify(typed)).toBe(written);
      for (const mark of [';', '\t']) expect(parseCsv(`x,${csvCell(typed)}`, mark).rows.flat().filter((c) => /^\s*[=+@-]/.test(c)), `${typed} read with ${mark}`).toEqual([]);
    }
  });
});

describe('import plan', () => {
  it('drops fields hidden for the caller and keeps the rest', () => {
    const p = buildImportPlan(D, 'customer', rep, 'en')!;
    expect(p.fields.map((f) => f.id)).toEqual(['customer_name', 'vat_number', 'phone']); // credit_limit hidden for sales_rep
    expect(buildImportPlan(D, 'customer', owner, 'en')!.fields.map((f) => f.id)).toContain('credit_limit');
  });
  it('denies without a create tool, and the bulk action always confirms', () => {
    expect(buildImportPlan(D, 'customer', accountant, 'en')).toBeNull();
    expect(buildImportPlan(D, 'nope', owner, 'en')).toBeNull();
    const p = buildImportPlan(D, 'customer', owner, 'en')!;
    expect(p.action).toMatchObject({ risk: 'R2', mode: 'confirm', id: 'bulk_import' });
    expect(canRunImport(p)).toBe(true);
  });
  it('maps headers by id or label in any language, once each, and flags missing required fields', () => {
    const p = buildImportPlan(D, 'customer', owner, 'en')!;
    expect(autoMap(['Customer name', 'الجوال', 'phone', 'junk'], p, D)).toEqual(['customer_name', 'phone', null, null]);
    expect(checkMapping([null, 'phone'], p)).toEqual([{ code: 'missingRequired', fieldId: 'customer_name' }]);
    expect(checkMapping(['phone', 'phone', 'customer_name'], p)[0]).toEqual({ code: 'duplicate', fieldId: 'phone' });
  });
});

describe('row validation', () => {
  const p = buildImportPlan(D, 'customer', owner, 'en')!;
  const map = ['customer_name', 'phone', 'credit_limit'];
  it('accepts valid rows, normalises Arabic digits, rejects bad ones with line numbers', () => {
    const r = validateRows([['Acme', '٠٥٠٠٠٠٠٠٠١', '1,200.50'], ['', 'abc', '1.234'], ['Beta', '', 'x']], map, p, D);
    expect(r.validCount).toBe(1);
    expect(r.rows[0]!.values).toMatchObject({ phone: '0500000001', credit_limit: '1200.50' });
    expect(r.rows[1]).toMatchObject({ line: 3 });
    expect(r.rows[1]!.errors.map((e) => e.code)).toEqual(['required', 'notPhone', 'tooPrecise']);
    expect(r.rows[2]!.errors.map((e) => e.code)).toEqual(['notNumber']);
    expect(validValues(r)).toEqual([r.rows[0]!.values]);
  });
  it('takes a value with no visible character as empty, and leaves the joiners and direction marks inside a text', () => {
    const name = p.fields.find((f) => f.id === 'customer_name')!;
    for (const empty of ['\u200e', '\u200f \u200c', '\u00ad', '\u061c', '\u3164', '\u2800\u00a0', '\ufe0f']) {
      expect(checkCell(name, empty, D), JSON.stringify(empty)).toEqual({ code: 'required' });
      expect(checkCell({ ...name, required: false }, empty, D)).toEqual({ value: '' });
    }
    for (const kept of ['خانه\u200cها', 'شركة\u200f (ABC)\u200e']) expect(checkCell(name, kept, D)).toEqual({ value: kept });
  });
  it('never carries values for unmapped or hidden fields', () => {
    const rp = buildImportPlan(D, 'customer', rep, 'en')!;
    const r = validateRows([['Acme', '999']], ['customer_name', 'credit_limit'], rp, D); // credit_limit is not importable for rep
    expect(Object.keys(r.rows[0]!.values)).not.toContain('credit_limit');
  });
  it('checks links against known records, dates and options', () => {
    const op = buildImportPlan(D, 'sales_order', owner, 'en')!;
    const r = validateRows([['CUST-001', '2026-02-30'], ['CUST-999', '2026-03-01']], ['customer', 'order_date'], op, D);
    expect(r.rows[0]!.errors.map((e) => e.code)).toEqual(['notDate']);
    expect(r.rows[1]!.errors.map((e) => e.code)).toEqual(['notLink']);
    const ip = buildImportPlan(D, 'item', owner, 'en')!;
    expect(validateRows([['Rice', 'RICE', 'carton']], ['item_name', 'item_code', 'unit'], ip, D).rows[0]!.values.unit).toBe('carton');
  });
  it('writes an error report as CSV with the problem per line', () => {
    const r = validateRows([['', '1']], ['customer_name', 'phone'], p, D);
    const csv = errorReportCsv(r, (id) => id, (c) => c, { line: 'Line', field: 'Field', problem: 'Problem', value: 'Value' });
    expect(csv).toBe('Line,Field,Problem,Value\r\n2,customer_name,required,\r\n2,phone,notPhone,1\r\n');
  });
});

describe('export model', () => {
  it('omits hidden fields and denies without a list tool', () => {
    expect(buildExportModel(D, 'customer', rep, 'en', 'No.')!.headers).not.toContain('Credit limit');
    const o = buildExportModel(D, 'customer', owner, 'en', 'No.')!;
    expect(o.headers).toContain('Credit limit');
    expect(o.csv.split('\r\n')[1]).toContain('CUST-001');
    expect(buildExportModel(D, 'customer', { roleIds: [] }, 'en', 'No.')).toBeNull();
  });
});

describe('bulk write', () => {
  it('goes through the placeholder and never executes', async () => {
    const p = buildImportPlan(D, 'customer', owner, 'en')!;
    expect(await submitAction({ entityId: 'customer', action: p.action!, values: {}, rows: [{ customer_name: 'A' }] })).toEqual({ status: 'waiting_for_gateway' });
  });
});

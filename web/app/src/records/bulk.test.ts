// WEB-024: CSV reader/writer, import mapping and validation, export view model.
import { describe, expect, it } from 'vitest';
import { csvCell, csvValue, parseCsv, toCsv } from './csv';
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
  it('neutralises a formula sign after a semicolon or a tab, where another spreadsheet starts a new cell', () => {
    for (const [typed, written] of [
      ['a;=1+1;b', `"a;'=1+1;b"`], ['a; +2', `"a; '+2"`], ['a\t@x', "a\t'@x"], ['\t=1', "'\t'=1"],
      ['12; 13', '"12; 13"'], ['2026-10-01', '2026-10-01'], ['SO-0012; rev-2', '"SO-0012; rev-2"'],
      ['a;"=1+1;x', `"a;""'=1+1;x"`], ['a; " @x', `"a; "" '@x"`], ['a\t""-b', `"a\t""""'-b"`],
    ] as const) {
      expect(csvCell(typed), JSON.stringify(typed)).toBe(written);
      for (const mark of [';', '\t']) expect(parseCsv(`x,${csvCell(typed)}`, mark).rows.flat().filter((c) => /^\s*[=+@-]/.test(c)), `${typed} read with ${mark}`).toEqual([]);
    }
  });
  it('neutralises a formula sign after a line break, where a spreadsheet that splits at a semicolon starts a new row', () => {
    for (const [typed, written] of [
      ['x\n=1+1;y', `"x\n'=1+1;y"`], ['x\r=1+1;y', `"x\r'=1+1;y"`], ['x\r\n=1+1;y', `"x\r\n'=1+1;y"`],
      ['Notes:\n- item', `"Notes:\n'- item"`], ['x\n "@y', `"x\n ""'@y"`], ["x\n'=1", `"x\n''=1"`],
    ] as const) {
      expect(csvCell(typed), JSON.stringify(typed)).toBe(written);
      expect(csvValue(parseCsv(csvCell(typed), ',').rows[0]![0]!), JSON.stringify(typed)).toBe(typed);
      for (const mark of [';', '\t']) expect(parseCsv(`x,${csvCell(typed)}`, mark).rows.flat().filter((c) => /^\s*[=+@-]/.test(c)), `${JSON.stringify(typed)} read with ${mark}`).toEqual([]);
    }
  });
  it('guards a cell that starts with a tab or a CR and then has plain text', () => {
    expect(csvCell('\tfoo')).toBe("'\tfoo");
    expect(csvCell('\rfoo')).toBe(`"'\rfoo"`);
  });
  it('gives back a foreign cell that the export would not have written, as it is', () => {
    for (const foreign of ['=1+1', "'a;=1", 'a\n=1']) expect(csvValue(foreign), JSON.stringify(foreign)).toBe(foreign);
  });
  it('guards a formula sign behind spaces or signs that nobody sees, and leaves a number there alone', () => {
    for (const [typed, written] of [[' =1+1', "' =1+1"], ['\u200f=1', "'\u200f=1"], ['\u00a0 @x', "'\u00a0 @x"], [' -5', ' -5'], ['\u200f-5', '\u200f-5']] as const) {
      expect(csvCell(typed), JSON.stringify(typed)).toBe(written);
    }
  });
});

describe('a record goes out as CSV and comes back the same', () => {
  const p = buildImportPlan(D, 'customer', owner, 'en')!;
  const name = p.fields.find((f) => f.id === 'customer_name')!;
  const back = (value: string) => validateRows(parseCsv(toCsv([['Customer name'], [value]])).rows.slice(1), ['customer_name'], p, D).rows[0]?.values.customer_name;

  it.each([
    'Notes:\n- item', 'Call\n+971 4 123', 'x\n=1+1;y', 'A normal note\nwith a second line', 'a; -b', "'=already quoted", "''=twice", ' =1+1', '\u200f=1', '\t=1', "a;'=b", "a; '-b", "'a; -b", "'-5", "'Best' shop", '=a;-b\t+c',
  ])('%j', (value) => expect(back(value)).toBe(value));

  it('for random texts from a fixed seed, each as the store holds it', () => {
    let seed = 948;
    const next = (n: number) => { seed = (seed * 48271) % 2147483647; return seed % n; };
    const signs = ['=', '+', '-', '@', "'", "'", '"', ';', ';', '\t', '\n', '\n', '\r', ' ', ' ', '\u200f', ',', 'a', '1', '.'];
    let held = 0;
    for (let i = 0; i < 5000; i++) {
      const typed = Array.from({ length: 1 + next(10) }, () => signs[next(signs.length)]!).join('');
      const stored = checkCell(name, typed, D);
      if (!('value' in stored) || !stored.value) continue;
      held++;
      expect(back(stored.value), JSON.stringify(stored.value)).toBe(stored.value);
    }
    expect(held).toBeGreaterThan(4000);
  });

  it('takes a typed CR or CRLF as it is stored, and gives that back', () => {
    for (const typed of ['x\r\n=1+1;y', 'x\r=1+1;y', 'Notes:\r\n- item']) {
      const stored = checkCell(name, typed, D) as { value: string };
      expect(back(stored.value), JSON.stringify(typed)).toBe(stored.value);
    }
  });

  it('keeps an apostrophe in a file that the export would not have written, and every apostrophe that is typed', () => {
    for (const own of ["'-5", "'Best' shop", "a; 'x", "=x; '-y", "'"]) expect(validateRows([[own]], ['customer_name'], p, D).rows[0]!.values.customer_name, own).toBe(own);
    expect(checkCell(name, "'=x", D)).toEqual({ value: "'=x" });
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
    expect(buildExportModel(D, 'customer', rep, 'en', 'No.', { yes: 'Yes', no: 'No' })!.headers).not.toContain('Credit limit');
    const o = buildExportModel(D, 'customer', owner, 'en', 'No.', { yes: 'Yes', no: 'No' })!;
    expect(o.headers).toContain('Credit limit');
    expect(o.csv.split('\r\n')[1]).toContain('CUST-001');
    expect(buildExportModel(D, 'customer', { roleIds: [] }, 'en', 'No.', { yes: 'Yes', no: 'No' })).toBeNull();
  });
});

describe('bulk write', () => {
  it('goes through the placeholder and never executes', async () => {
    const p = buildImportPlan(D, 'customer', owner, 'en')!;
    expect(await submitAction({ entityId: 'customer', action: p.action!, values: {}, rows: [{ customer_name: 'A' }] })).toEqual({ status: 'waiting_for_gateway' });
  });
});

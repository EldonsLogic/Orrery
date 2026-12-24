// Small pure CSV reader and writer for WEB-024. No dependency, no browser access. .xlsx is NOT parsed here (see Q-179).
export type CsvParse = { rows: string[][]; error?: 'unterminatedQuote' };

const DELIMS = [',', ';', '\t'] as const;

/** Picks the delimiter that appears most in the first line outside quotes (comma wins ties). */
export function detectDelimiter(text: string): string {
  const counts = new Map<string, number>(DELIMS.map((d) => [d, 0]));
  let quoted = false;
  for (const ch of text) {
    if (ch === '"') quoted = !quoted;
    else if (!quoted && (ch === '\n' || ch === '\r')) break;
    else if (!quoted && counts.has(ch)) counts.set(ch, (counts.get(ch) ?? 0) + 1);
  }
  return DELIMS.reduce((best, d) => ((counts.get(d) ?? 0) > (counts.get(best) ?? 0) ? d : best), ',' as string);
}

/** RFC 4180 style: quotes, doubled quotes, CRLF or LF inside quotes, BOM stripped. Fully empty lines are dropped. */
export function parseCsv(input: string, delimiter?: string): CsvParse {
  const text = input.charCodeAt(0) === 0xfeff ? input.slice(1) : input;
  const d = delimiter ?? detectDelimiter(text);
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = '';
  let quoted = false;
  let touched = false; // the current row has any character
  const endCell = () => { row.push(cell); cell = ''; };
  const endRow = () => {
    endCell();
    if (touched || row.some((c) => c !== '')) rows.push(row);
    row = []; touched = false;
  };
  for (let i = 0; i < text.length; i++) {
    const ch = text[i]!;
    if (quoted) {
      if (ch === '"') {
        if (text[i + 1] === '"') { cell += '"'; i++; } else quoted = false;
      } else cell += ch;
      continue;
    }
    if (ch === '"' && cell === '') { quoted = true; touched = true; }
    else if (ch === d) { endCell(); touched = true; }
    else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && text[i + 1] === '\n') i++;
      endRow();
    } else { cell += ch; touched = true; }
  }
  if (quoted) return { rows, error: 'unterminatedQuote' };
  if (touched || cell !== '') endRow();
  return { rows: rows.filter((r) => r.some((c) => c.trim() !== '')) };
}

const NUMBER = /^-?\d+(\.\d+)?$/;

// After the apostrophes it may already carry: a tab or a CR, or a formula sign behind nothing that shows.
const FORMULA_START = /^(?:[\t\r]|[\s\p{Cf}]*[=+\-@])/u;
const UNSEEN = /^[\p{Zs}\p{Cf}]+/u;

function guard(value: string): string {
  const inner = value.replace(/([;\t\r\n][ "']*)(?=[=+\-@])/g, "$1'");
  const body = value.replace(/^'+/, '');
  return FORMULA_START.test(body) && !NUMBER.test(body.replace(UNSEEN, '')) ? `'${inner}` : inner;
}

/**
 * One cell for a CSV a person will open in a spreadsheet. A value that starts with = + - @, also behind spaces or signs that
 * nobody sees, or with a tab or CR, would run as a formula, so the cell gets a leading apostrophe (plain numbers are left
 * alone). A spreadsheet that splits at a semicolon or a tab starts a new cell there, and a new row at a line break inside the
 * value, so a formula sign after any of these gets it too, also behind spaces or quotes. A value that already has an apostrophe in such a place gets one more, so that `csvValue` can
 * give back exactly what was here. Quotes when needed.
 */
export function csvCell(value: string): string {
  const safe = guard(value);
  return /[",\n\r;]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe;
}

/** A cell of a file on its way in: the apostrophes `csvCell` adds come off. Text that `csvCell` would not have written stays. */
export function csvValue(cell: string): string {
  const inner = (s: string) => s.replace(/([;\t\r\n][ "']*)'(?=[=+\-@])/g, '$1');
  return [inner(cell.replace(/^'/, '')), inner(cell)].find((value) => guard(value) === cell) ?? cell;
}

export const toCsv = (rows: ReadonlyArray<ReadonlyArray<string>>): string => rows.map((r) => r.map(csvCell).join(',')).join('\r\n') + '\r\n';

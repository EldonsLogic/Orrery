// WEB-062: the made-up examples of the online judge demo. Each JSON file beside this one is written by the product's own
// code through services/studio/tests/test_product_samples.py, which keeps them equal. A page draws a file only when it has
// the whole shape the page reads; amounts stay text.
import connectionsFile from './connections.json';
import controlsFile from './controls.json';
import documentsFile from './documents.json';
import filesFile from './files.json';
import memoryFile from './memory.json';

export type Qr = { seller: string; vatNumber: string; time: string; total: string; vat: string };
export type Paper = { html: string; qr: Qr | null };
export type Documents = { saudi: Paper; uae?: Paper; receipt: Paper }; // no UAE invoice until CMP-046 is done
export type Status = 'ready' | 'ask' | 'stopped';
export type Finding = { code: string; params: { stated?: string; expected?: string; qty?: string; currency?: string; base?: string; variants?: string[] } };
export type FileRow = { row: number; number: string; date: string; party: string; qty: string; unit_price: string; total: string; currency: string; status: Status; findings: Finding[] };
export type Files = { baseCurrency: string; rows: FileRow[] };
export type Connections = { cases: Array<{ id: string; channel: string; outcome: 'allowed' | 'refused'; code: string | null }> };
export type Memory = {
  masking: Array<{ lang: 'en' | 'ar'; before: string; after: string }>;
  notes: Array<{ id: string; text: string | null; outcome: 'kept' | 'setAside' | 'refused'; code: string | null }>;
};
export type Controls = {
  budget: { limit: number; used: number; asked: number; allowed: boolean };
  audit: { entries: string[]; passed: number; changed: number; changedTo: string; code: string };
  switch: { before: boolean[]; after: boolean[] };
  usage: { used: number; allowance: number; asked: number; allowed: boolean };
};

type Check = (v: unknown) => boolean;
const record = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);
const str: Check = (v) => typeof v === 'string';
const num: Check = (v) => Number.isSafeInteger(v);
const bool: Check = (v) => typeof v === 'boolean';
const orNull = (of: Check): Check => (v) => v === null || of(v);
const oneOf = (...all: string[]): Check => (v) => all.includes(v as string);
const list = (of: Check): Check => (v) => Array.isArray(v) && v.length > 0 && v.every(of);
const shape = (keys: Record<string, Check>): Check => (v) => record(v) && Object.entries(keys).every(([k, ok]) => ok(v[k]));

const paper = shape({ html: str, qr: orNull(shape({ seller: str, vatNumber: str, time: str, total: str, vat: str })) });
const finding = shape({ code: str, params: record });
const count = shape({ used: num, asked: num, allowed: bool });

const read =
  <T>(check: Check) =>
  (value: unknown): T | null =>
    check(value) ? (value as T) : null;

export const readDocuments = read<Documents>(shape({ saudi: paper, uae: (v) => v === undefined || paper(v), receipt: paper }));
export const readFiles = read<Files>(
  shape({
    baseCurrency: str,
    rows: list(
      shape({ row: num, number: str, date: str, party: str, qty: str, unit_price: str, total: str, currency: str, status: oneOf('ready', 'ask', 'stopped'), findings: (v) => Array.isArray(v) && v.every(finding) }),
    ),
  }),
);
export const readConnections = read<Connections>(shape({ cases: list(shape({ id: str, channel: str, outcome: oneOf('allowed', 'refused'), code: orNull(str) })) }));
export const readMemory = read<Memory>(
  shape({
    masking: list(shape({ lang: oneOf('en', 'ar'), before: str, after: str })),
    notes: list(shape({ id: str, text: orNull(str), outcome: oneOf('kept', 'setAside', 'refused'), code: orNull(str) })),
  }),
);
export const readControls = read<Controls>(
  shape({
    budget: (v) => count(v) && num((v as Record<string, unknown>).limit),
    audit: shape({ entries: list(str), passed: num, changed: num, changedTo: str, code: str }),
    switch: shape({ before: list(bool), after: list(bool) }),
    usage: (v) => count(v) && num((v as Record<string, unknown>).allowance),
  }),
);

export const documents = readDocuments(documentsFile);
export const files = readFiles(filesFile);
export const connections = readConnections(connectionsFile);
export const memory = readMemory(memoryFile);
export const controls = readControls(controlsFile);

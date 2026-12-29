// The judge demo's practice company (WEB-062): `GET /v1/demo/practice`, same origin, proved by the session cookie like the
// other demo calls. The answer is what `practise()` in services/studio/practice returns. It is drawn only when it has the
// whole shape the page reads and says of itself that it is a stand-in; amounts stay text.
import { readCompany, type Refusal, type Text } from '../../demo/company';
import { AMOUNT, isLocal } from '../../home/practice';
import { isOwed, type Owed } from '../../home/practiceParts';
import { isMatch, isText } from '../../lib/liveData';

export type { Text };
export type Step = { kind: string; label: Text; count: number; /** What it set up, as many as the count says. */ names?: { en: string[]; ar: string[] }; /** Of the parts switched on: which names are only samples, counted from 0. */ samples?: number[] };
export type Row = { metric: string; label: Text; expected: string; actual: string | null; currency: string; status: string; statusLabel: Text };
export type Held = { id: string; kind: string; label: Text; date: string; partyName: Text; amount: string; currency: string; reason: Text; approvers: Text[]; /** The order of an invoice, the invoice of a payment. */ against: string | null };
export type Practice = {
  standIn: true;
  realSystemBuilt: false;
  planDigest: string;
  /** Whether the plan says that the company is registered for VAT. */
  vatRegistered: boolean;
  notices: { company: Text; build: Text; teamCheck: Text; month: Text };
  build: { steps: Step[]; stepCount: number; checks: { total: number; passed: number }; leftOut: Text[]; tools: { total: number; readOnly: number; needPerson: number } };
  month: { period: [string, string]; verdict: string; verdictLabel: Text; documents: number; orders: number; rows: Row[]; /** What customers owe in the end, while a payment waits. */ owed?: Owed; warnings: Array<{ label: Text }>; notTested: Text[] };
  held: Held[];
  /** The ids this judge approved so far. */
  approved: string[];
};

export type PracticeAnswer = { kind: 'ready'; data: Practice } | Refusal;

type Check = (v: unknown) => boolean;
const record = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);
const str: Check = (v) => isText(v, 64); // ids and codes
const count: Check = (v) => Number.isSafeInteger(v) && (v as number) >= 0;
const amount: Check = (v) => isMatch(v, AMOUNT);
const day: Check = (v) => typeof v === 'string' && /^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$/.test(v);
const currency: Check = (v) => typeof v === 'string' && /^[A-Z]{3}$/.test(v);
const list = (of: Check): Check => (v) => Array.isArray(v) && v.every(of);
const shape = (keys: Record<string, Check>): Check => (v) => record(v) && Object.entries(keys).every(([k, ok]) => ok(v[k]));
const text: Check = isLocal;

/** The names behind a count are as many as it says; an older stored answer has none. */
const namesOf = (names: unknown, count: number) =>
  names === undefined || (record(names) && [names.en, names.ar].every((of) => list((v) => isText(v, 600))(of) && (of as unknown[]).length === count));

const samplesOf = (samples: unknown, all: number) => samples === undefined || list((v) => count(v) && (v as number) < all)(samples);

const practice = shape({
  standIn: (v) => v === true,
  realSystemBuilt: (v) => v === false,
  planDigest: (v) => isText(v, 200),
  vatRegistered: (v) => typeof v === 'boolean',
  notices: shape({ company: text, build: text, teamCheck: text, month: text }),
  build: shape({
    steps: list((v) => shape({ kind: str, label: text, count })(v) && namesOf((v as Step).names, (v as Step).count) && samplesOf((v as Step).samples, (v as Step).count)),
    stepCount: count,
    checks: shape({ total: count, passed: count }),
    leftOut: list(text),
    tools: shape({ total: count, readOnly: count, needPerson: count }),
  }),
  month: shape({
    period: (v) => Array.isArray(v) && v.length === 2 && v.every(day),
    verdict: str,
    verdictLabel: text,
    documents: count,
    orders: count,
    rows: list(shape({ metric: str, label: text, expected: amount, actual: (v) => v === null || amount(v), currency, status: str, statusLabel: text })),
    owed: (v) => v === undefined || isOwed(v),
    warnings: list(shape({ label: text })),
    notTested: list(text),
  }),
  held: list(shape({ id: str, kind: str, label: text, date: day, partyName: text, amount, currency, reason: text, approvers: list(text), against: (v) => v === null || str(v) })),
  approved: list(str),
});

export const readPractice = (signal?: AbortSignal): Promise<PracticeAnswer> => readCompany<Practice>('practice', practice, signal);

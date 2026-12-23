// The judge demo's practice company (WEB-062): `GET /v1/demo/practice`, same origin, proved by the session cookie like the
// other demo calls. The answer is what `practise()` in services/studio/practice returns. It is drawn only when it has the
// whole shape the page reads and says of itself that it is a stand-in; amounts stay text.
export type Text = { en: string; ar: string };
export type Step = { kind: string; label: Text; count: number };
export type Row = { metric: string; label: Text; expected: string; actual: string | null; currency: string; status: string; statusLabel: Text };
export type Held = { id: string; kind: string; label: Text; date: string; partyName: Text; amount: string; currency: string; reason: Text; approvers: Text[] };
export type Practice = {
  standIn: true;
  realSystemBuilt: false;
  planDigest: string;
  notices: { company: Text; build: Text; teamCheck: Text; month: Text };
  build: { steps: Step[]; stepCount: number; checks: { total: number; passed: number }; leftOut: Text[]; tools: { total: number; readOnly: number; needPerson: number } };
  month: { period: [string, string]; verdict: string; verdictLabel: Text; documents: number; orders: number; rows: Row[]; warnings: Array<{ label: Text }>; notTested: Text[] };
  held: Held[];
};

export type PracticeAnswer =
  | { kind: 'ready'; data: Practice }
  | { kind: 'notApproved' }
  | { kind: 'refused'; message: Text }
  | { kind: 'signedOut' }
  | { kind: 'error' };

type Check = (v: unknown) => boolean;
const record = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);
const str: Check = (v) => typeof v === 'string';
const count: Check = (v) => Number.isSafeInteger(v) && (v as number) >= 0;
const amount: Check = (v) => typeof v === 'string' && /^-?\d+(\.\d+)?$/.test(v);
const day: Check = (v) => typeof v === 'string' && /^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$/.test(v);
const currency: Check = (v) => typeof v === 'string' && /^[A-Z]{3}$/.test(v);
const list = (of: Check): Check => (v) => Array.isArray(v) && v.every(of);
const shape = (keys: Record<string, Check>): Check => (v) => record(v) && Object.entries(keys).every(([k, ok]) => ok(v[k]));
const text = shape({ en: str, ar: str });

const practice = shape({
  standIn: (v) => v === true,
  realSystemBuilt: (v) => v === false,
  planDigest: str,
  notices: shape({ company: text, build: text, teamCheck: text, month: text }),
  build: shape({
    steps: list(shape({ kind: str, label: text, count })),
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
    warnings: list(shape({ label: text })),
    notTested: list(text),
  }),
  held: list(shape({ id: str, kind: str, label: text, date: day, partyName: text, amount, currency, reason: text, approvers: list(text) })),
});

export async function readPractice(signal?: AbortSignal): Promise<PracticeAnswer> {
  try {
    const res = await fetch('/v1/demo/practice', { cache: 'no-store', credentials: 'same-origin', redirect: 'error', signal });
    const body: unknown = await res.json().catch(() => null);
    if (res.status === 200 && practice(body)) return { kind: 'ready', data: body as Practice };
    if (res.status === 401) return { kind: 'signedOut' };
    const error = record(body) && record(body.error) ? body.error : undefined;
    const message = error && text(error.message) ? (error.message as Text) : undefined;
    // A refusal of the plan or the month carries its own words; any other 409 means there is no approved plan yet.
    if (message && String(error?.code).startsWith('PRACTICE-')) return { kind: 'refused', message };
    if (res.status === 409) return { kind: 'notApproved' };
    return message ? { kind: 'refused', message } : { kind: 'error' };
  } catch {
    return { kind: 'error' };
  }
}

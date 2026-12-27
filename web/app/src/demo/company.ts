// WEB-062: how every page of the judge's practice company talks to the service: `GET /v1/demo/practice`, `records` and
// `figures`, and `POST /v1/demo/practice/release`. Same origin, proved by the session cookie. The browser names the items to
// approve and the plan they were shown for; every figure is the service's own.
import { isBusy, patientFetch } from './patient';

export type Text = { en: string; ar: string };
export type Refusal =
  | { kind: 'signedOut' }
  | { kind: 'notApproved' }
  /** In the service's own words. `again`: it is only busy, so asking again can help. */
  | { kind: 'refused'; message: Text; again: boolean }
  | { kind: 'error' };
export type Part = 'practice' | 'records' | 'figures';

const record = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);
const text = (v: unknown): v is Text => record(v) && typeof v.en === 'string' && typeof v.ar === 'string';
const errorOf = (body: unknown): Record<string, unknown> => (record(body) && record(body.error) ? body.error : {});

async function ask<T>(path: string, init: RequestInit, read: (body: unknown) => T | undefined): Promise<{ kind: 'ready'; data: T } | Refusal> {
  try {
    const res = await patientFetch(path, { cache: 'no-store', credentials: 'same-origin', redirect: 'error', ...init });
    const body: unknown = await res.json().catch(() => null);
    if (res.status === 200) {
      const data = read(body);
      return data === undefined ? { kind: 'error' } : { kind: 'ready', data };
    }
    if (res.status === 401) return { kind: 'signedOut' };
    const { code, message } = errorOf(body);
    if (res.status === 409 && code === 'not_approved') return { kind: 'notApproved' };
    return text(message) ? { kind: 'refused', message, again: isBusy(res.status, body) } : { kind: 'error' };
  } catch {
    return { kind: 'error' };
  }
}

/** One part of the practice company. `sound` checks the whole shape the page reads; without it nothing is drawn. */
export const readCompany = <T>(part: Part, sound: (body: unknown) => boolean, signal?: AbortSignal) =>
  ask(`/v1/demo/${part}`, { signal }, (body) => (sound(body) ? (body as T) : undefined));

/** The name on the approved plan, for the line above the pages of the practice company. */
export const readName = (signal?: AbortSignal) =>
  ask('/v1/demo/company', { signal }, (body) => (record(body) && text(body.company) ? body.company : undefined));

/** Approves items that wait. The pages read their figures again afterwards; asking twice for the same item changes nothing. */
export const approveItems = (ids: ReadonlyArray<string>, planDigest: string) =>
  ask('/v1/demo/practice/release', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ ids, planDigest }) }, (body) =>
    record(body) && Number.isSafeInteger(body.waiting) ? (body.waiting as number) : undefined,
  );

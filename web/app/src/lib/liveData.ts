import type { SessionClaims } from './session';

/**
 * Live data for the reports and department screens (WEB-006, WEB-025). Off unless the build sets
 * NEXT_PUBLIC_LIVE_DATA=1; the default is synthetic fixtures. No server route answers these paths yet (Q-895), and
 * they need the gateway session cookie (Q-270 item 5), so with the flag on the screens show a plain error.
 */
export const liveDataEnabled = () => process.env.NEXT_PUBLIC_LIVE_DATA === '1';

/** A new tenant, role set or session version must drop everything on screen and read again. */
export const identityOf = (c: SessionClaims) => JSON.stringify([c.tenantId, [...c.roles].sort(), c.sessionVersion]);

export type HttpOptions = { fetch?: typeof fetch; timeoutMs?: number };
export type Answer = { ok: true; body: unknown } | { ok: false; code: string };

/**
 * One request to a same-origin path (callers pass constants and closed or pattern-checked ids). The browser sends the
 * HttpOnly session cookie; no token, tenant or role is ever sent. The server's error text is never kept: only a code
 * from `known` passes through.
 */
export async function requestJson(path: string, opts: HttpOptions, known: ReadonlyArray<string>, body?: object): Promise<Answer> {
  const doFetch = opts.fetch ?? ((...a: Parameters<typeof fetch>) => globalThis.fetch(...a));
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), opts.timeoutMs ?? 15_000);
  try {
    const res = await doFetch(path, {
      method: body ? 'POST' : 'GET',
      headers: body ? { 'content-type': 'application/json', accept: 'application/json' } : { accept: 'application/json' },
      body: body ? JSON.stringify(body) : undefined,
      signal: abort.signal,
      cache: 'no-store',
      credentials: 'same-origin',
      redirect: 'error',
    });
    const json: unknown = await res.json().catch(() => null);
    if (res.ok) return { ok: true, body: json };
    const code = isObject(json) && typeof json.code === 'string' && known.includes(json.code) ? json.code : null;
    return { ok: false, code: code ?? (res.status === 401 || res.status === 403 ? 'denied' : 'other') };
  } catch {
    return { ok: false, code: 'network' };
  } finally {
    clearTimeout(timer);
  }
}

export const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);
export const isText = (v: unknown, max = 200): v is string => typeof v === 'string' && v.length <= max;
export const isMatch = (v: unknown, re: RegExp): v is string => typeof v === 'string' && re.test(v);
export const isOneOf = <T extends string>(v: unknown, set: ReadonlyArray<T>): v is T => (set as ReadonlyArray<unknown>).includes(v);
export const listOf = <T>(v: unknown, item: (x: unknown) => x is T, max = 100): v is T[] => Array.isArray(v) && v.length <= max && v.every(item);

export const ID = /^[a-z0-9_]{1,64}$/;
export const METRIC = /^[a-z0-9_]{1,32}(\.[a-z0-9_]{1,48}){1,3}$/;
export const CURRENCY = /^[A-Z]{3}$/;
export const MONTH = /^\d{4}-(0[1-9]|1[0-2])$/;
export const DAY = /^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$/;

/** Money stays a decimal string and counts stay integers; anything else is refused. */
export const isFigure = (unit: unknown, value: unknown, currency: unknown): boolean =>
  unit === 'money'
    ? isMatch(value, /^-?\d{1,18}(\.\d{1,4})?$/) && isMatch(currency, CURRENCY)
    : unit === 'count' && Number.isSafeInteger(value) && currency === null;

/** The last twelve months, newest first. The current month is as of today. UTC. */
export function recentPeriods(now: Date): Array<{ period: string; as_of: string }> {
  const day = (d: Date) => d.toISOString().slice(0, 10);
  return Array.from({ length: 12 }, (_, i) => {
    const end = i === 0 ? now : new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - i + 1, 0));
    return { period: day(end).slice(0, 7), as_of: day(end) };
  });
}

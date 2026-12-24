import { useEffect, useState } from 'react';
import type { SessionClaims } from './session';

/**
 * Live data for the reports and department screens (WEB-006, WEB-025). Off unless the build sets
 * NEXT_PUBLIC_LIVE_DATA=1; the default is synthetic fixtures. The server routes (OPR-046) are off in deployed
 * environments (ADR-0126 item 15) and need the gateway session cookie (Q-270 item 5), so with the flag on the screens
 * show a plain error.
 */
export const liveDataEnabled = () => process.env.NEXT_PUBLIC_LIVE_DATA === '1';

/** A new tenant, person, role set or session version must drop everything on screen and read again. */
export const identityOf = (c: SessionClaims) => JSON.stringify([c.tenantId, c.personId, [...c.roles].sort(), c.sessionVersion]);

/** A list that could not be read, with the closed code that says why. */
export class ListRefused extends Error {
  constructor(readonly code: string, readonly retryAfter?: number) {
    super('list unavailable');
  }
}

/** Tells the page when the list call is refused because the sign-in ended, so it can say so. Arguments of `list` pass through. */
export function useListDenied<P extends { list(...args: unknown[]): Promise<unknown> }>(create: () => P) {
  const [denied, setDenied] = useState(false);
  const [port] = useState(() => {
    const inner = create();
    const list = (...args: unknown[]) =>
      inner.list(...args).catch((e: unknown) => {
        if (e instanceof ListRefused && e.code === 'denied') setDenied(true);
        throw e;
      });
    return { ...inner, list } as P;
  });
  return { port, denied };
}

export type HttpOptions = { fetch?: typeof fetch; timeoutMs?: number };
export type Answer = { ok: true; body: unknown } | { ok: false; code: string; retryAfter?: number };

/** Codes every route may answer with (contract report-routes.md): a refused request and a rate limit. */
const ROUTE_CODES = ['bad_request', 'rate_limited'];
const MAX_WAIT = 300;

/** Retry-After in whole seconds, at most five minutes. A date or text is not a wait the screen can honour. */
const waitOf = (h: string | null) => (h !== null && /^\d{1,20}$/.test(h) ? Math.min(Number(h), MAX_WAIT) : undefined);

/** Why a list could not be read, for the screen: the closed code and the wait, if any. */
export type ListFailure = { code: string; retryAfter?: number };
export const failureOf = (e: unknown): ListFailure => (e instanceof ListRefused ? { code: e.code, retryAfter: e.retryAfter } : { code: 'network' });

/** Whole seconds left of a wait, counted from a deadline so a hidden tab does not lag. */
export function useCooldown(seconds: number | undefined) {
  const [left, setLeft] = useState(seconds ?? 0);
  // A new wait counts from the first render that sees it: set in an effect, it would leave one frame with no wait.
  const [of, setOf] = useState(seconds);
  if (of !== seconds) {
    setOf(seconds);
    setLeft(seconds ?? 0);
  }
  useEffect(() => {
    setLeft(seconds ?? 0); // a last tick of the old wait may have come in between
    if (!seconds) return;
    const end = Date.now() + seconds * 1000;
    const id = setInterval(() => {
      const n = Math.max(0, Math.ceil((end - Date.now()) / 1000));
      setLeft(n);
      if (n === 0) clearInterval(id);
    }, 250);
    return () => clearInterval(id);
  }, [seconds]);
  return left;
}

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
    // Only a body that is not JSON reads as empty; a connection that drops halfway through an answer is a network error.
    const json: unknown = await res.json().catch((e: Error) => {
      if (res.ok && e.name !== 'SyntaxError') throw e;
      return null;
    });
    if (res.ok) return { ok: true, body: json };
    const code = isObject(json) && typeof json.code === 'string' && [...known, ...ROUTE_CODES].includes(json.code) ? json.code : null;
    // A 429 is a rate limit even when its body is not in the route's shape (the gateway has its own error shape).
    const out = { ok: false as const, code: code ?? (res.status === 401 || res.status === 403 ? 'denied' : res.status === 429 ? 'rate_limited' : 'other') };
    const retryAfter = out.code === 'rate_limited' ? waitOf(res.headers.get('retry-after')) : undefined;
    return retryAfter ? { ...out, retryAfter } : out;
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

/** True when a label key names a group of messages: the screen would show the raw key. */
export const isGroupKey = (messages: object, key: string) =>
  typeof key.split('.').reduce<unknown>((at, part) => (isObject(at) && Object.hasOwn(at, part) ? at[part] : undefined), messages) === 'object';

export const ID = /^[a-z0-9_]{1,64}$/;
export const METRIC = /^[a-z0-9_]{1,32}(\.[a-z0-9_]{1,48}){1,3}$/;
export const CURRENCY = /^[A-Z]{3}$/;
export const MONTH = /^\d{4}-(0[1-9]|1[0-2])$/;
export const DAY = /^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$/;

/** Money stays a decimal string and counts stay integers; anything else is refused. */
export const isFigure = (unit: unknown, value: unknown, currency: unknown): boolean =>
  unit === 'money'
    ? isMatch(value, /^-?\d{1,18}(\.\d{1,6})?$/) && isMatch(currency, CURRENCY)
    : unit === 'count' && Number.isSafeInteger(value) && currency === null;

/** The last twelve months, newest first. The current month is as of today. UTC. */
export function recentPeriods(now: Date): Array<{ period: string; as_of: string }> {
  const day = (d: Date) => d.toISOString().slice(0, 10);
  return Array.from({ length: 12 }, (_, i) => {
    const end = i === 0 ? now : new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - i + 1, 0));
    return { period: day(end).slice(0, 7), as_of: day(end) };
  });
}

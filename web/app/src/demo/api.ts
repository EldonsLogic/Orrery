// The online judge demo's own routes (WEB-062, ADR-0141, services/studio/online.py). Same origin; the browser sends the
// session cookie and no script can read it. Every failure is an answer the screen can show.
import { isBusy, patientFetch } from './patient';

/** A service that hangs is given up after this long, so that the page can say so. Each try and each wait of a busy one has this time. */
export const WAIT_MS = 20_000;

const call = async (path: string, { signal, ...init }: RequestInit = {}): Promise<{ status: number; body: Record<string, unknown> | null }> => {
  const limit = new AbortController();
  const stop = () => limit.abort();
  signal?.addEventListener('abort', stop, { once: true });
  let timer: ReturnType<typeof setTimeout> | undefined;
  const startAgain = () => {
    clearTimeout(timer);
    timer = setTimeout(stop, WAIT_MS);
  };
  try {
    const res = await patientFetch(`/v1/demo/${path}`, { cache: 'no-store', credentials: 'same-origin', redirect: 'error', ...init, signal: limit.signal }, startAgain);
    // A request that the front door turns away (nginx.conf, @busy) never reached the service, and its page is no JSON.
    const turnedAway = res.status === 429 ? { error: { code: 'busy' } } : null;
    return { status: res.status, body: (await res.json().catch(() => turnedAway)) as Record<string, unknown> | null };
  } finally {
    clearTimeout(timer);
  }
};
const post = (path: string, body: unknown) => call(path, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });

export type DemoSession = { signedIn: boolean; ended?: true };

/** Null when the service gave no answer to use. `busy`: it was asked again for as long as a page does, and had no time. */
export async function demoSession(signal?: AbortSignal): Promise<DemoSession | 'busy' | null> {
  try {
    const { status, body } = await call('session', { signal });
    if (status === 401) return (body?.error as { code?: unknown } | undefined)?.code === 'ended' ? { signedIn: false, ended: true } : { signedIn: false };
    if (isBusy(status, body)) return 'busy';
    if (status !== 200 || typeof body?.signedIn !== 'boolean') return null;
    return { signedIn: body.signedIn };
  } catch {
    return null;
  }
}

/** As many messages as the service sends (MAX_TURNS in online.py); a longer answer is cut to its latest ones. */
export const MAX_TURNS = 100;
/** What was said before this page opened. `older` is true when the service no longer holds the first messages; `thread` is
 * the id of the latest reply, which the next message names. */
export type DemoConversation = { turns: ReadonlyArray<{ role: 'user' | 'assistant'; text: string }>; older: boolean; thread?: string };

/** Null when it could not be read. The text is untrusted: it is shown as text only. */
export async function demoConversation(signal?: AbortSignal): Promise<DemoConversation | 'signed_out' | null> {
  try {
    const { status, body } = await call('conversation', { signal });
    if (status === 401) return 'signed_out';
    if (status !== 200 || !Array.isArray(body?.turns)) return null;
    const turns = (body.turns as Array<{ role?: unknown; text?: unknown } | null>).flatMap((m) =>
      (m?.role === 'owner' || m?.role === 'seshna') && typeof m.text === 'string' ? [{ role: m.role === 'owner' ? ('user' as const) : ('assistant' as const), text: m.text }] : [],
    );
    return { turns: turns.slice(-MAX_TURNS), older: body.older === true || turns.length > MAX_TURNS, ...(typeof body.thread === 'string' ? { thread: body.thread } : {}) };
  } catch {
    return null;
  }
}

/** Ids of the steps the chat offers after its latest message, in order; none when they could not be read. */
export async function demoNext(signal?: AbortSignal): Promise<ReadonlyArray<string>> {
  try {
    const { status, body } = await call('next', { signal });
    return status === 200 && Array.isArray(body?.next) ? body.next.filter((x): x is string => typeof x === 'string') : [];
  } catch {
    return [];
  }
}

export const SIGN_IN_ERRORS = ['wrong_passcode', 'too_many_tries', 'full_today', 'full_here', 'unavailable', 'busy', 'ended'] as const;
export type SignInError = (typeof SIGN_IN_ERRORS)[number] | 'generic';

/** Null when signed in, otherwise why not. */
export async function demoSignIn(passcode: string): Promise<SignInError | null> {
  try {
    const { status, body } = await post('sign-in', { passcode });
    if (status === 200) return null;
    const code = (body?.error as { code?: unknown } | undefined)?.code;
    return SIGN_IN_ERRORS.find((c) => c === code) ?? 'generic';
  } catch {
    return 'generic';
  }
}

/** `restart` deletes this visitor's answers; `sign-out` also ends the session, so that nobody opens them again.
 * A 401 means that the session is already gone or the demo has ended: nothing is left to do, and the next page is the sign-in.
 * `busy`: the service deleted nothing. `unknown`: the answer was lost or is not clear, and the service may have deleted; asking again is safe. */
export async function demoLeave(how: 'restart' | 'sign-out'): Promise<'done' | 'signed_out' | 'busy' | 'unknown'> {
  try {
    const { status, body } = await post(how, {});
    return status === 200 ? 'done' : status === 401 ? 'signed_out' : isBusy(status, body) ? 'busy' : 'unknown';
  } catch {
    return 'unknown';
  }
}

/** `code` is null once it was used, until the next one. */
export type PhoneCode = { code: string | null; seconds: number };

export async function demoPhone(signal?: AbortSignal): Promise<PhoneCode | null> {
  try {
    const { status, body } = await call('phone', { signal });
    const code = body?.code;
    if (status !== 200 || typeof body?.seconds !== 'number' || !(code === null || (typeof code === 'string' && /^\d{6}$/.test(code)))) return null;
    return { code, seconds: Math.min(Math.max(Math.ceil(body.seconds), 1), 30) };
  } catch {
    return null;
  }
}

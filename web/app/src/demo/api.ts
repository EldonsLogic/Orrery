// The online judge demo's own routes (WEB-062, ADR-0140, services/studio/online.py). Same origin; the browser sends the
// session cookie and no script can read it. Every failure is an answer the screen can show.
const call = async (path: string, init: RequestInit = {}): Promise<{ status: number; body: Record<string, unknown> | null }> => {
  const res = await fetch(`/v1/demo/${path}`, { cache: 'no-store', credentials: 'same-origin', redirect: 'error', ...init });
  return { status: res.status, body: (await res.json().catch(() => null)) as Record<string, unknown> | null };
};
const post = (path: string, body: unknown) => call(path, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });

export type DemoSession = { signedIn: boolean; /** Seshna's latest reply, '' before the first one. */ last: string };

/** Null when the service could not be reached. */
export async function demoSession(signal?: AbortSignal): Promise<DemoSession | null> {
  try {
    const { status, body } = await call('session', { signal });
    if (status !== 200 || typeof body?.signedIn !== 'boolean') return null;
    return { signedIn: body.signedIn, last: typeof body.last === 'string' ? body.last : '' };
  } catch {
    return null;
  }
}

export const SIGN_IN_ERRORS = ['wrong_passcode', 'too_many_tries', 'full_today', 'full_here', 'unavailable'] as const;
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

export async function demoRestart(): Promise<boolean> {
  try {
    return (await post('restart', {})).status === 200;
  } catch {
    return false;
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

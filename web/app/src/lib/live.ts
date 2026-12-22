/**
 * WEB-062 live flag. Unset (the default, and every deployed build): the screens use their fixtures. Set
 * `NEXT_PUBLIC_SERVICES_URL` at build or dev time and the chat and Blueprint screens talk to the local demo host
 * (`services/studio/apphost.py`) with its synthetic token. Only a loopback origin is accepted, so a build can never
 * send a token elsewhere; a bad value keeps live mode on and fails, it never falls back to fixtures.
 */
export type LiveServices = { url: string; token: string; /** The online judge demo (ADR-0140): same origin, session cookie, no token in the page. */ online?: boolean };

/** Build-time switch of the online judge demo, off by default. Only `services/studio/online.py` serves such a build. */
export const onlineDemo = () => process.env.NEXT_PUBLIC_DEMO_ONLINE === '1';

const LOOPBACK = /^http:\/\/(localhost|127\.0\.0\.1)(:\d{1,5})?$/;

export function parseLive(url: string | undefined, token: string | undefined): LiveServices | null {
  if (!url) return null;
  const ok = LOOPBACK.test(url);
  return { url: ok ? url : '', token: ok ? (token ?? '') : '' };
}

export const liveServices = (): LiveServices | null =>
  onlineDemo() ? { url: '', token: '', online: true } : parseLive(process.env.NEXT_PUBLIC_SERVICES_URL, process.env.NEXT_PUBLIC_DEMO_TOKEN);

/** Rejects instead of sending a request without an address or a token. */
export async function demoToken(live: LiveServices): Promise<string> {
  if (!live.url || !live.token) throw new Error('live services are not configured');
  return live.token;
}

/** How a request proves who asks: the token locally, the session cookie (which scripts cannot read) online. */
export async function access(live: LiveServices): Promise<{ headers: Record<string, string>; credentials: RequestCredentials }> {
  if (live.online) return { headers: {}, credentials: 'same-origin' };
  return { headers: { authorization: `Bearer ${await demoToken(live)}` }, credentials: 'omit' };
}

/**
 * WEB-062 live flag. Unset (the default, and every deployed build): the screens use their fixtures. Set
 * `NEXT_PUBLIC_SERVICES_URL` at build or dev time and the chat and Blueprint screens talk to the local demo host
 * (`services/studio/apphost.py`) with its synthetic token. Only a loopback origin is accepted, so a build can never
 * send a token elsewhere; a bad value keeps live mode on and fails, it never falls back to fixtures.
 */
export type LiveServices = { url: string; token: string };

const LOOPBACK = /^http:\/\/(localhost|127\.0\.0\.1)(:\d{1,5})?$/;

export function parseLive(url: string | undefined, token: string | undefined): LiveServices | null {
  if (!url) return null;
  const ok = LOOPBACK.test(url);
  return { url: ok ? url : '', token: ok ? (token ?? '') : '' };
}

export const liveServices = (): LiveServices | null => parseLive(process.env.NEXT_PUBLIC_SERVICES_URL, process.env.NEXT_PUBLIC_DEMO_TOKEN);

/** Rejects instead of sending a request without an address or a token. */
export async function demoToken(live: LiveServices): Promise<string> {
  if (!live.url || !live.token) throw new Error('live services are not configured');
  return live.token;
}

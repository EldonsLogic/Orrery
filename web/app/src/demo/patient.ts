/** How long a busy service is given before the page asks it again. */
export const BUSY_MS = 2000;

const pause = (ms: number, signal?: AbortSignal | null) =>
  new Promise<void>((done, stop) => {
    const timer = setTimeout(done, ms);
    signal?.addEventListener('abort', () => (clearTimeout(timer), stop(signal.reason)), { once: true });
  });

export const isBusy = (status: number, body: unknown): boolean =>
  status === 429 && (body as { error?: { code?: unknown } | null } | null)?.error?.code === 'busy';

/**
 * `fetch` to the online judge demo (WEB-062). When the service says that it is busy it has done nothing yet, so the same
 * request goes out once more by itself, after a short wait. The second answer is final.
 */
export async function patientFetch(path: string, init: RequestInit): Promise<Response> {
  const res = await fetch(path, init);
  if (res.status !== 429 || !isBusy(429, await res.clone().json().catch(() => null))) return res;
  await pause(BUSY_MS, init.signal);
  return fetch(path, init);
}

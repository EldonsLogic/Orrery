/** How long a busy service is given before the page asks it again. */
export const BUSY_MS = 2000;
/** How often it is asked again before the page says so: a room of judges may open their companies at one moment. */
export const BUSY_TRIES = 3;

const pause = (ms: number, signal?: AbortSignal | null) =>
  new Promise<void>((done, stop) => {
    const timer = setTimeout(done, ms);
    signal?.addEventListener('abort', () => (clearTimeout(timer), stop(signal.reason)), { once: true });
  });

export const isBusy = (status: number, body: unknown): boolean =>
  status === 429 && (body as { error?: { code?: unknown } | null } | null)?.error?.code === 'busy';

/**
 * `fetch` to the online judge demo (WEB-062). When the service says that it is busy it has done nothing yet, so the same
 * request goes out again by itself, each time after a short wait. The last answer is final.
 */
export async function patientFetch(path: string, init: RequestInit, onStep?: () => void): Promise<Response> {
  for (let left = BUSY_TRIES; ; left--) {
    onStep?.(); // before each try and before each wait, so that a caller's time limit counts one step, not all of them
    const res = await fetch(path, init);
    if (left === 0 || res.status !== 429 || !isBusy(429, await res.clone().json().catch(() => null))) return res;
    onStep?.();
    await pause(BUSY_MS, init.signal);
  }
}

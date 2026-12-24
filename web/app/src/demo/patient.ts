/** How long a busy service is given before the page asks it again. */
export const BUSY_MS = 2000;
/** How often it is asked again, for about half a minute, before the page says so: a room of judges may open their companies at one moment. */
export const BUSY_TRIES = 14;

const pause = (ms: number, signal?: AbortSignal | null) =>
  new Promise<void>((done, stop) => {
    const timer = setTimeout(done, ms);
    signal?.addEventListener('abort', () => (clearTimeout(timer), stop(signal.reason)), { once: true });
  });

export const isBusy = (status: number, body: unknown): boolean =>
  status === 429 && (body as { error?: { code?: unknown } | null } | null)?.error?.code === 'busy';

// Requests that wait for a busy service. The block above the page says so once, whatever waits (BusyLine in DemoArea.tsx).
let waiting = 0;
const watchers = new Set<() => void>();
const waits = (by: 1 | -1) => {
  waiting += by;
  for (const tell of watchers) tell();
};
export const busyNow = () => waiting > 0;
export const watchBusy = (tell: () => void) => {
  watchers.add(tell);
  return () => void watchers.delete(tell);
};

/**
 * `fetch` to the online judge demo (WEB-062). When the service says that it is busy it has done nothing yet, so the same
 * request goes out again by itself, each time after a short wait. The last answer is final.
 */
export async function patientFetch(path: string, init: RequestInit): Promise<Response> {
  let told = false;
  try {
    for (let left = BUSY_TRIES; ; left--) {
      const res = await fetch(path, init);
      if (left === 0 || res.status !== 429 || !isBusy(429, await res.clone().json().catch(() => null))) return res;
      if (!told) waits(1);
      told = true;
      await pause(BUSY_MS, init.signal);
    }
  } finally {
    if (told) waits(-1);
  }
}

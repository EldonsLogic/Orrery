/** How long a busy service is given before each further question: half a minute in all, then the page says so and offers "Try
 * again". A room of judges may open their companies at one moment. */
export const BUSY_GAPS: ReadonlyArray<number> = [2000, 3000, 5000, 8000, 12_000];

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
 * `fetch` to the online judge demo (WEB-062). A page that is only read is asked for again by itself when the service is busy:
 * after the time its answer names (Retry-After), and each time after a longer wait. The last answer is final. An approval, a
 * code, a question or a deletion goes out once: the person who pressed the button reads the answer and presses again.
 */
export async function patientFetch(path: string, init: RequestInit, onStep?: () => void): Promise<Response> {
  let told = false;
  try {
    for (let asked = 0; ; asked++) {
      onStep?.(); // before each try and before each wait, so that a caller's time limit counts one step, not all of them
      const res = await fetch(path, init);
      const gap = BUSY_GAPS[asked];
      if (gap === undefined || (init.method ?? 'GET') !== 'GET' || res.status !== 429 || !isBusy(429, await res.clone().json().catch(() => null))) return res;
      if (!told) waits(1);
      told = true;
      onStep?.();
      await pause(Math.max(gap, 1000 * (Number(res.headers.get('retry-after')) || 0)), init.signal);
    }
  } finally {
    if (told) waits(-1);
  }
}

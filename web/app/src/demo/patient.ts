/** The longest wait before each further question to a busy service: half a minute of waiting in all, then the page says so and
 * offers "Try again". A room of judges may open their companies at one moment. */
export const BUSY_GAPS: ReadonlyArray<number> = [2000, 3000, 5000, 8000, 12_000];
/** A service that names a longer wait than this is not waited for: the person reads that it is busy and presses "Try again".
 * With its spread it stays below the time limit of one step (WAIT_MS in api.ts). */
export const MOST_WAIT = 15_000;
/** Nothing is asked again after this long, also when each answer came late. */
export const MOST_TIME = 60_000;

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
 * not before the time its answer names (Retry-After, in whole seconds; a date or a word is no wait), and each time after a longer
 * one, up to a quarter apart from other pages that were turned away at the same moment. The last answer is final. An approval, a
 * code, a question or a deletion goes out once: the person who pressed the button reads the answer and presses again.
 */
export async function patientFetch(path: string, init: RequestInit, onStep?: () => void): Promise<Response> {
  const began = Date.now();
  let told = false;
  try {
    for (let asked = 0; ; asked++) {
      onStep?.(); // before each try and before each wait, so that a caller's time limit counts one step, not all of them
      const res = await fetch(path, init);
      const gap = BUSY_GAPS[asked];
      if (gap === undefined || (init.method ?? 'GET') !== 'GET' || res.status !== 429 || !isBusy(429, await res.clone().json().catch(() => null))) return res;
      const header = res.headers.get('retry-after') ?? '';
      const named = /^\d+$/.test(header) ? 1000 * Number(header) : 0;
      const spread = Math.random() / 4;
      const wait = Math.max(gap * (1 - spread), named * (1 + spread));
      if (named > MOST_WAIT || Date.now() - began + wait > MOST_TIME) return res;
      if (!told) waits(1);
      told = true;
      onStep?.();
      await pause(wait, init.signal);
    }
  } finally {
    if (told) waits(-1);
  }
}

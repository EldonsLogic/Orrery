/** The longest wait before each further question to a busy service: half a minute of waiting in all, then the page says so and
 * offers "Try again". A room of judges may open their companies at one moment. */
export const BUSY_GAPS: ReadonlyArray<number> = [2000, 3000, 5000, 8000, 12_000];
/** A service that names a longer wait than this is not waited for: the person reads that it is busy and presses "Try again".
 * With its spread it stays below the time limit of one step (WAIT_MS in api.ts). */
export const MOST_WAIT = 15_000;
/** Nothing is asked again after this long, also when each answer came late. */
export const MOST_TIME = 60_000;
/** While the judge's own company is being made, the service says so (`error.making`): a page asks again for this long, counted from
 * its first question, and these waits use none of BUSY_GAPS or MOST_TIME. services/studio/load_check.py keeps to the same time. */
export const MAKING_LIMIT = 180_000;
const isMaking = (body: unknown): boolean => (body as { error?: { making?: unknown } | null }).error?.making === true;

const pause = (ms: number, signal?: AbortSignal | null) =>
  new Promise<void>((done, stop) => {
    const timer = setTimeout(done, ms);
    signal?.addEventListener('abort', () => (clearTimeout(timer), stop(signal.reason)), { once: true });
  });

export const isBusy = (status: number, body: unknown): boolean =>
  status === 429 && (body as { error?: { code?: unknown } | null } | null)?.error?.code === 'busy';

// Requests that wait for a busy service. The block above the page says so once, whatever waits (BusyLine in DemoArea.tsx).
export type Waiting = 'making' | 'busy';
const waiting: Record<Waiting, number> = { making: 0, busy: 0 };
const watchers = new Set<() => void>();
const waits = (kind: Waiting, by: 1 | -1) => {
  waiting[kind] += by;
  for (const tell of watchers) tell();
};
/** A company that is being made is said before a busy service: it is this judge's own, and it ends by itself. */
export const busyNow = (): Waiting | null => (waiting.making > 0 ? 'making' : waiting.busy > 0 ? 'busy' : null);
export const watchBusy = (tell: () => void) => {
  watchers.add(tell);
  return () => void watchers.delete(tell);
};

/**
 * `fetch` to the online judge demo (WEB-062). A page that is only read is asked for again by itself when the service is busy:
 * not before the time its answer names (Retry-After, in whole seconds; a date or a word is no wait), and each time after a longer
 * one. Each wait is up to a quarter longer than that, never shorter, so that pages turned away at the same moment come back apart. The last answer is final. An approval, a
 * code, a question or a deletion goes out once: the person who pressed the button reads the answer and presses again.
 */
export async function patientFetch(path: string, init: RequestInit, onStep?: () => void): Promise<Response> {
  const began = Date.now();
  let busyFrom = began; // a wait for the judge's own company uses nothing of the minute of a busy service
  let told: Waiting | null = null;
  try {
    for (let asked = 0; ; ) {
      onStep?.(); // before each try and before each wait, so that a caller's time limit counts one step, not all of them
      const res = await fetch(path, init);
      if ((init.method ?? 'GET') !== 'GET' || res.status !== 429) return res;
      const body: unknown = await res.clone().json().catch(() => null);
      if (!isBusy(429, body)) return res;
      const kind: Waiting = isMaking(body) ? 'making' : 'busy';
      const gap = kind === 'making' ? 1000 : BUSY_GAPS[asked++];
      const header = res.headers.get('retry-after') ?? '';
      const named = /^\d+$/.test(header) ? 1000 * Number(header) : 0;
      if (gap === undefined || named > MOST_WAIT) return res;
      const wait = Math.max(gap, named) * (1 + Math.random() / 4);
      const until = Date.now() + wait;
      if (kind === 'making' ? until - began > MAKING_LIMIT : until - busyFrom > MOST_TIME) return res;
      if (kind === 'making') busyFrom = until;
      if (told !== kind) {
        waits(kind, 1);
        if (told) waits(told, -1);
        told = kind;
      }
      onStep?.();
      await pause(wait, init.signal);
    }
  } finally {
    if (told) waits(told, -1);
  }
}

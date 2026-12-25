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

/** While the judge's own company is being made, the service says so (`error.making`): a page asks again for this long, counted from
 * its first question, and these waits use none of BUSY_GAPS. services/studio/load_check.py keeps to the same time. */
export const MAKING_LIMIT = 180_000;
const isMaking = (body: unknown): boolean => (body as { error?: { making?: unknown } | null }).error?.making === true;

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
 * after the time its answer names (Retry-After), and each time after a longer wait. The last answer is final. An approval, a
 * code, a question or a deletion goes out once: the person who pressed the button reads the answer and presses again.
 */
export async function patientFetch(path: string, init: RequestInit, onStep?: () => void): Promise<Response> {
  let told: Waiting | null = null;
  const from = Date.now();
  try {
    for (let asked = 0; ; ) {
      onStep?.(); // before each try and before each wait, so that a caller's time limit counts one step, not all of them
      const res = await fetch(path, init);
      if ((init.method ?? 'GET') !== 'GET' || res.status !== 429) return res;
      const body: unknown = await res.clone().json().catch(() => null);
      if (!isBusy(429, body)) return res;
      const named = 1000 * (Number(res.headers.get('retry-after')) || 0);
      const kind: Waiting = isMaking(body) ? 'making' : 'busy';
      let wait = Math.max(named, 1000);
      if (kind === 'making') {
        if (Date.now() - from + wait > MAKING_LIMIT) return res;
      } else {
        const gap = BUSY_GAPS[asked++];
        if (gap === undefined) return res;
        wait = Math.max(gap, named);
      }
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

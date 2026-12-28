import { parseFrame, type Frame, type Notification, type Surface } from './wire';

/**
 * State of the notification stream (OPR-027). Transport is behind `UpdatesPort` (`ssePort.ts`, or the fake).
 * Read-only: nothing here sends a decision or changes data. The tenant and roles are never part of a request
 * (ADR-0097 item 1). The cursor is kept in memory and passed back exactly as received.
 */
export type UpdatesRequest = { surfaces: Surface[]; cursor?: string };
/** `denied` is a 401 or 403; `cursor_refused` is the 400 for an expired or invalid cursor. */
export type EndReason = 'finished' | 'failed' | 'cursor_refused' | 'denied';
export type UpdatesPort = {
  /** Opens one stream. Returns a function that closes it. */
  open(request: UpdatesRequest, on: { frame: (raw: unknown) => void; end: (reason: EndReason) => void }): () => void;
};

export type UpdatesState = {
  /** `denied` means access ended: reconnecting cannot help. */
  status: 'idle' | 'connecting' | 'live' | 'closed' | 'error' | 'denied';
  /** Newest first. */
  items: Notification[];
  /** Goes up on every `live.update` of that surface, so a view of it knows to reload. */
  revisions: Record<Surface, number>;
  cursor: string | null;
  /** Streams that failed with no stream since that stayed up or ran to its end. */
  failures: number;
};

export const MAX_ITEMS = 100;
/** A stream that still delivers this long after its start has stayed up: several server polls (2 s each). */
export const HEALTHY_MS = 10_000;

const initial: UpdatesState = { status: 'idle', items: [], revisions: { board: 0, inbox: 0, hr: 0, agents: 0 }, cursor: null, failures: 0 };
/** Access ended: keep nothing on screen. */
const revoked: UpdatesState = { ...initial, status: 'denied' };

export function createUpdatesClient(port: UpdatesPort, surfaces: Surface[]) {
  let state = initial;
  let stop: (() => void) | null = null;
  let generation = 0;
  let retriedDenial = false; // cleared by a healthy stream only, so a server that keeps denying cannot loop
  let startedAt = 0; // of the stream now open
  const listeners = new Set<() => void>();
  const set = (patch: Partial<UpdatesState>) => {
    state = { ...state, ...patch };
    listeners.forEach((l) => l());
  };

  const close = () => {
    generation += 1; // anything still arriving from the old stream is ignored
    stop?.();
    stop = null;
  };

  const failed = () => set({ status: 'error', failures: state.failures + 1 });
  const finished = () => {
    retriedDenial = false;
    set({ status: 'closed', failures: 0 });
  };

  const apply = (f: Frame) => {
    if (f.type === 'started') {
      startedAt = Date.now();
      return set({ status: 'live' });
    }
    if (state.status !== 'live') return;
    if (f.type === 'finished' || f.type === 'error') {
      close();
      if (f.type === 'finished') return finished();
      if (!f.denied) return failed();
      // Nothing stays on screen. The token the stream opened with may only have expired: one fresh connect.
      set(revoked);
      if (retriedDenial) return;
      retriedDenial = true;
      return connect();
    }
    // Frames soon after the start prove little: a feed can fail on its second poll every time.
    const healthy = Date.now() - startedAt >= HEALTHY_MS;
    if (healthy) retriedDenial = false;
    const failures = healthy ? 0 : state.failures;
    if (f.type === 'ping') return set({ cursor: f.cursor, failures });
    const surface = f.type === 'live' ? f.surface : f.item.surface;
    if (!surfaces.includes(surface)) return;
    if (f.type === 'live') {
      return set({ cursor: f.cursor, failures, revisions: { ...state.revisions, [surface]: state.revisions[surface] + 1 } });
    }
    set({ cursor: f.cursor, failures, items: [f.item, ...state.items.filter((i) => i.id !== f.item.id)].slice(0, MAX_ITEMS) });
  };

  const connect = () => {
    close();
    const mine = generation;
    const sent = state.cursor;
    set({ status: 'connecting' });
    const closeStream = port.open(sent === null ? { surfaces } : { surfaces, cursor: sent }, {
      frame: (raw) => {
        if (mine !== generation) return;
        const f = parseFrame(raw);
        if (f) apply(f);
      },
      end: (reason) => {
        if (mine !== generation) return;
        close();
        if (reason === 'cursor_refused' && sent !== null) {
          // Roles, subject or surfaces may have changed (ADR-0097 item 4): drop what the old grant showed.
          set({ cursor: null, items: [], revisions: initial.revisions });
          return connect(); // once: the new attempt carries no cursor
        }
        if (reason === 'denied') return set(revoked);
        if (reason === 'finished') return finished();
        failed();
      },
    });
    if (mine === generation) stop = closeStream;
    else closeStream();
  };

  return {
    connect,
    close,
    getState: () => state,
    subscribe(listener: () => void) {
      listeners.add(listener);
      return () => void listeners.delete(listener);
    },
  };
}

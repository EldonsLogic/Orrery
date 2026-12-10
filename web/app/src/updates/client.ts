import { parseFrame, type Frame, type Notification, type Surface } from './wire';

/**
 * State of the notification stream (OPR-027). Transport is behind `UpdatesPort`; only the fake exists so far.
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
};

export const MAX_ITEMS = 100;

const initial: UpdatesState = { status: 'idle', items: [], revisions: { board: 0, inbox: 0, hr: 0 }, cursor: null };
/** Access ended: keep nothing on screen. */
const revoked: UpdatesState = { ...initial, status: 'denied' };

export function createUpdatesClient(port: UpdatesPort, surfaces: Surface[]) {
  let state = initial;
  let stop: (() => void) | null = null;
  let generation = 0;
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

  const apply = (f: Frame) => {
    if (f.type === 'started') return set({ status: 'live' });
    if (state.status !== 'live') return;
    if (f.type === 'finished' || f.type === 'error') {
      close();
      if (f.type === 'error' && f.denied) return set(revoked);
      return set({ status: f.type === 'finished' ? 'closed' : 'error' });
    }
    if (f.type === 'ping') return set({ cursor: f.cursor });
    const surface = f.type === 'live' ? f.surface : f.item.surface;
    if (!surfaces.includes(surface)) return;
    if (f.type === 'live') {
      return set({ cursor: f.cursor, revisions: { ...state.revisions, [surface]: state.revisions[surface] + 1 } });
    }
    set({ cursor: f.cursor, items: [f.item, ...state.items.filter((i) => i.id !== f.item.id)].slice(0, MAX_ITEMS) });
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
        set({ status: reason === 'finished' ? 'closed' : 'error' });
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

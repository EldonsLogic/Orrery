import type { EndReason, UpdatesPort, UpdatesRequest } from './client';
import type { Surface } from './wire';

/** Fake feed with synthetic frames in the wire shape of services/operate/agui. No network. */
export const started = () => ({ type: 'RUN_STARTED', threadId: 'updates_run1', runId: 'run1' });

export const ping = (cursor: string) => ({ type: 'CUSTOM', name: 'live.ping', value: { cursor } });

export const live = (cursor: string, surface: Surface = 'board') => ({
  type: 'CUSTOM',
  name: 'live.update',
  value: { surface, change: 'updated', refType: 'card', refId: 'card_1', cursor },
});

export const note = (id: string, cursor: string, over: Record<string, unknown> = {}) => ({
  type: 'CUSTOM',
  name: 'notification.new',
  value: {
    id,
    surface: 'board',
    kind: 'item_created',
    titleKey: 'notifications.board.item_created',
    severity: 'info',
    change: 'created',
    refType: 'card',
    refId: 'card_1',
    params: { name: 'Sample card' },
    message: 'WIRE MESSAGE',
    cursor,
    ...over,
  },
});

export const fixtureFrames: unknown[] = [
  started(),
  note('n1', 'c1.sample1', { surface: 'hr', kind: 'item_updated', refType: 'leave_request', refId: 'leave_1', params: { name: 'Sample leave request' } }),
  note('n2', 'c1.sample2', { surface: 'inbox', kind: 'approval_needed', severity: 'attention', refType: 'thread', refId: 'thread_1', params: { name: 'عميل تجريبي', count: '2' } }),
  note('n3', 'c1.sample3', { kind: 'mention', severity: 'urgent', params: { name: 'Sample card' } }),
  note('n4', 'c1.sample4', { surface: 'agents', kind: 'run_drafts', severity: 'attention', refType: 'agent', refId: 'sch_1', params: { count: '4' } }),
  live('c1.sample4'),
];

export function createFakeFeed() {
  let on: Parameters<UpdatesPort['open']>[1] | null = null;
  const feed = {
    requests: [] as UpdatesRequest[],
    closed: 0,
    open(request: UpdatesRequest, handlers: Parameters<UpdatesPort['open']>[1]) {
      feed.requests.push(request);
      on = handlers;
      return () => void (feed.closed += 1);
    },
    emit: (raw: unknown) => on?.frame(raw),
    end: (reason: EndReason) => on?.end(reason),
  };
  return feed;
}

/** The port the mounted view uses until the gateway cookie session exists (Q-270 item 5): replays `fixtureFrames`
 * and stays open. Synthetic data only, no network. */
export function createFixturePort(
  // Nothing changes in the fixture data, so the default replays no `live.update`: no screen is mounted again for it.
  frames: unknown[] = fixtureFrames.filter((f) => (f as { name?: string }).name !== 'live.update'),
): UpdatesPort {
  return {
    open(_request, on) {
      let open = true;
      queueMicrotask(() => frames.forEach((f) => open && on.frame(f)));
      return () => void (open = false);
    },
  };
}

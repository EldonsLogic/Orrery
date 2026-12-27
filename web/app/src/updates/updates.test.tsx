// OPR-027: web client for notification.new and live.update, on a fake feed. Everything on the wire is untrusted.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it, vi } from 'vitest';
import { renderToString } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../i18n';
import { createUpdatesClient, HEALTHY_MS, MAX_ITEMS, type EndReason } from './client';
import { createFakeFeed, fixtureFrames, live, note, ping, started } from './fake';
import { UpdatesView } from './UpdatesView';
import { KINDS_OF, parseFrame, SURFACES, type Surface } from './wire';

const open = (surfaces: Surface[] = ['board', 'inbox', 'hr']) => {
  const feed = createFakeFeed();
  const client = createUpdatesClient(feed, surfaces);
  client.connect();
  return { feed, client };
};
const render = (locale: 'en' | 'ar', frames: unknown[], extra: { end?: EndReason; digits?: 'latn' | 'arab' } = {}) => {
  const { feed, client } = open();
  frames.forEach(feed.emit);
  if (extra.end) feed.end(extra.end);
  return renderToString(
    <div dir={locale === 'ar' ? 'rtl' : 'ltr'}>
      <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
        <UpdatesView state={client.getState()} onRetry={() => {}} numberingSystem={extra.digits} />
      </NextIntlClientProvider>
    </div>,
  );
};
/** A notification frame with fields of the value overridden. */
const bad = (over: Record<string, unknown>) => {
  const f = note('n1', 'c1.a');
  return { ...f, value: { ...(f.value as object), ...over } };
};

describe('wire parser', () => {
  it('reads the three custom events and keeps only known fields', () => {
    const n = parseFrame({ ...bad({ html: '<b>', url: 'https://e.test' }), extra: 1 });
    expect(n).toMatchObject({ type: 'notification', cursor: 'c1.a', item: { id: 'n1', surface: 'board', params: { name: 'Sample card' } } });
    expect(JSON.stringify(n)).not.toMatch(/html|e\.test|titleKey|message|extra/);
    expect(parseFrame(live('c1.b'))).toMatchObject({ type: 'live', surface: 'board', cursor: 'c1.b' });
    expect(parseFrame(ping('c1.c'))).toEqual({ type: 'ping', cursor: 'c1.c' });
  });
  it.each([
    ['surface', { surface: 'finance' }],
    ['kind', { kind: 'constructor' }],
    ['severity', { severity: 'red' }],
    ['change', { change: 'x' }],
    ['refType', { refType: 'invoice' }],
    ['refId', { refId: '../x' }],
    ['id', { id: '<i>' }],
    ['cursor', { cursor: 'a b' }],
    ['params shape', { params: ['x'] }],
    ['unknown param', { params: { href: 'x' } }],
    ['non-text param', { params: { name: { __html: 'x' } } }],
    ['long param', { params: { name: 'x'.repeat(201) } }],
    ['kind for its surface', { kind: 'run_done' }],
    ['kind for agents', { surface: 'agents', refType: 'agent', refId: 'sch_1' }],
    ['refType for its surface', { refType: 'agent' }],
    ['refType for agents', { surface: 'agents', kind: 'run_done' }],
  ])('drops a notification with a bad %s', (_what, over) => {
    expect(parseFrame(bad(over))).toBeNull();
  });
  it('reads what is told about a scheduled agent', () => {
    const told = { surface: 'agents', kind: 'run_drafts', refType: 'agent', refId: 'sch_1a2b', params: { count: '4' } };
    expect(parseFrame(bad(told))).toMatchObject({ type: 'notification', item: told });
  });
  it('drops other event types, other custom names and non-objects', () => {
    for (const f of [null, 'x', [], { type: 'RAW' }, { type: 'CUSTOM', name: 'approval.pending', value: {} }, { type: 'TEXT_MESSAGE_CONTENT', delta: 'x' }]) {
      expect(parseFrame(f)).toBeNull();
    }
  });
});

describe('client', () => {
  it('ignores everything before the run starts', () => {
    const { feed, client } = open();
    feed.emit(note('n1', 'c1.a'));
    expect(client.getState().items).toEqual([]);
    expect(client.getState().status).toBe('connecting');
  });
  it('lists newest first, replaces a repeated id and caps the list', () => {
    const { feed, client } = open();
    feed.emit(started());
    for (let i = 0; i <= MAX_ITEMS; i++) feed.emit(note(`n${i}`, `c1.${i}`));
    feed.emit(note('n5', 'c1.again'));
    const ids = client.getState().items.map((i) => i.id);
    expect(ids).toHaveLength(MAX_ITEMS);
    expect(ids[0]).toBe('n5');
    expect(ids.filter((i) => i === 'n5')).toHaveLength(1);
    expect(ids).not.toContain('n0');
  });
  it('counts live updates per surface so a view knows to reload', () => {
    const { feed, client } = open();
    [started(), live('c1.a'), live('c1.b', 'hr')].forEach(feed.emit);
    expect(client.getState().revisions).toEqual({ board: 1, inbox: 0, hr: 1, agents: 0 });
  });
  it('drops surfaces it did not ask for', () => {
    const { feed, client } = open(['board']);
    [started(), note('n1', 'c1.a', { surface: 'hr' }), live('c1.b', 'hr')].forEach(feed.emit);
    expect(client.getState()).toMatchObject({ items: [], cursor: null });
  });
  it.each([
    ['an item', note('n1', 'c1.OPAQUE_-x')],
    ['a live update', live('c1.OPAQUE_-x')],
    ['a heartbeat', ping('c1.OPAQUE_-x')],
  ])('sends the cursor of %s back unchanged on reconnect', (_what, frame) => {
    const { feed, client } = open();
    expect(feed.requests[0]).toEqual({ surfaces: ['board', 'inbox', 'hr'] });
    [started(), frame].forEach(feed.emit);
    feed.end('failed');
    expect(client.getState().status).toBe('error');
    client.connect();
    expect(feed.requests[1]).toEqual({ surfaces: ['board', 'inbox', 'hr'], cursor: 'c1.OPAQUE_-x' });
  });
  it('retries once without a cursor when the server refuses it', () => {
    const { feed, client } = open();
    [started(), ping('c1.old')].forEach(feed.emit);
    feed.end('finished');
    client.connect();
    feed.end('cursor_refused');
    expect(feed.requests[2]).toEqual({ surfaces: ['board', 'inbox', 'hr'] });
    feed.end('cursor_refused'); // refused with no cursor: an error, never a loop
    expect(feed.requests).toHaveLength(3);
    expect(client.getState().status).toBe('error');
  });
  it('drops what the old authorization showed when the cursor is refused', () => {
    const { feed, client } = open();
    [started(), note('n1', 'c1.a', { surface: 'hr' }), live('c1.b', 'hr')].forEach(feed.emit);
    feed.end('finished');
    client.connect();
    feed.end('cursor_refused'); // for example: the HR role was withdrawn while disconnected
    expect(client.getState()).toMatchObject({ status: 'connecting', items: [], revisions: { board: 0, inbox: 0, hr: 0, agents: 0 }, cursor: null });
  });
  it('treats an error frame as the end and ignores what follows', () => {
    const { feed, client } = open();
    [started(), { type: 'RUN_ERROR', message: 'secret detail', code: 'forbidden' }, note('n1', 'c1.a')].forEach(feed.emit);
    expect(client.getState()).toMatchObject({ status: 'error', items: [] });
    expect(JSON.stringify(client.getState())).not.toContain('secret');
  });
  const deny = { type: 'RUN_ERROR', message: 'x', code: 'permission_denied' };
  it('clears what it holds when the connection is refused, and does not retry', () => {
    const { feed, client } = open();
    [started(), note('n1', 'c1.a')].forEach(feed.emit);
    feed.end('denied');
    expect(client.getState()).toMatchObject({ status: 'denied', items: [], cursor: null });
    expect(feed.requests).toHaveLength(1);
  });
  // The token the stream opened with can expire during it: one fresh connect tells that from lost access.
  it('clears at once on a revocation mid-stream, then tries one fresh connect', () => {
    const { feed, client } = open();
    [started(), note('n1', 'c1.a'), deny].forEach(feed.emit);
    expect(client.getState()).toMatchObject({ status: 'connecting', items: [], cursor: null });
    expect(feed.requests[1]).toEqual({ surfaces: ['board', 'inbox', 'hr'] });
    [started(), ping('c1.b'), deny].forEach(feed.emit);
    expect(client.getState()).toMatchObject({ status: 'denied', items: [], cursor: null });
    expect(feed.requests).toHaveLength(2);
  });
  it('allows that retry again only after a stream has run to its end', () => {
    const { feed, client } = open();
    [started(), deny, started(), { type: 'RUN_FINISHED' }].forEach(feed.emit);
    client.connect();
    [started(), deny].forEach(feed.emit);
    expect(client.getState().status).toBe('connecting');
    expect(feed.requests).toHaveLength(4);
  });
  it.each([
    ['a heartbeat', ping('c1.p')],
    ['a live update', live('c1.p')],
    ['an item', note('n1', 'c1.p')],
  ])('%s clears the failures and allows the denial retry only once the stream has stayed up', (_what, frame) => {
    vi.useFakeTimers();
    const { feed, client } = open();
    [started(), deny].forEach(feed.emit); // the one retry is used
    feed.end('failed');
    client.connect();
    [started(), frame].forEach(feed.emit);
    vi.advanceTimersByTime(HEALTHY_MS - 1);
    feed.emit(frame);
    expect(client.getState().failures).toBe(1);
    vi.advanceTimersByTime(1);
    feed.emit(frame);
    expect(client.getState().failures).toBe(0);
    feed.end('failed'); // a cut stream after that: the next expiry still gets its retry
    client.connect();
    [started(), deny].forEach(feed.emit);
    expect(client.getState().status).toBe('connecting');
    vi.useRealTimers();
  });
  it('a stream that only just started does not allow the denial retry again', () => {
    const { feed, client } = open();
    [started(), deny, started(), ping('c1.p')].forEach(feed.emit);
    feed.end('failed');
    client.connect();
    [started(), deny].forEach(feed.emit);
    expect(client.getState().status).toBe('denied');
  });
  it('ignores a closed connection', () => {
    const { feed, client } = open();
    feed.emit(started());
    client.close();
    feed.emit(note('n1', 'c1.a'));
    expect(client.getState().items).toEqual([]);
    expect(feed.closed).toBe(1);
  });
});

describe('screen', () => {
  for (const l of ['en', 'ar'] as const) {
    const m = messages[l].notifications;
    it(`has a title for every surface and kind, with no placeholder (${l})`, () => {
      for (const s of SURFACES) for (const k of KINDS_OF[s]) expect((m.titles[s] as Record<string, string>)[k]).toMatch(/^[^{}<]+$/);
    });
    it(`renders items from the catalog, not from the wire (${l})`, () => {
      const out = render(l, fixtureFrames);
      expect(out).toContain(m.title);
      expect(out).toContain(m.titles.board.mention);
      expect(out).toContain(m.severity.urgent);
      expect(out).not.toContain('WIRE MESSAGE');
      expect(out).not.toMatch(/style="[^"]*(?:left|right)\s*:/);
    });
    it(`renders an item whose params were all withheld (${l})`, () => {
      const out = render(l, [started(), note('n1', 'c1.a', { params: {} })]);
      expect(out).toContain(m.titles.board.item_created);
      expect(out).not.toContain('<bdi');
    });
  }
  it('renders params as isolated plain text: no HTML, no placeholder expansion, no bidi controls', () => {
    const out = render('en', [started(), note('n1', 'c1.a', { params: { name: '<img src=x onerror=alert(1)>', label: '{count} ‮evil', count: '3' } })]);
    expect(out).not.toContain('<img');
    expect(out).toContain('&lt;img');
    expect(out).toContain('{count} evil');
    expect(out).not.toContain('‮');
    expect(out.match(/<bdi/g)).toHaveLength(3);
  });
  const region = (html: string) => /<span[^>]*role="status"[^>]*>(.*?)<\/span><(?:div|p|ul|\/section)/.exec(html)?.[1];
  it('keeps one polite region on the page before and after the first item, announcing only the title', () => {
    const empty = render('en', [started()]);
    expect(empty.match(/role="status"/g)).toHaveLength(1);
    expect(region(empty)).toBe('');
    const one = render('en', [started(), note('n1', 'c1.a')]);
    expect(one.match(/role="status"/g)).toHaveLength(1);
    expect(region(one)).toContain(messages.en.notifications.titles.board.item_created);
    expect(region(one)).not.toContain('Sample card');
    expect(one).not.toContain('aria-live');
  });
  it('says access ended and offers no reconnect', () => {
    for (const l of ['en', 'ar'] as const) {
      const out = render(l, [started()], { end: 'denied' });
      expect(out).toContain(messages[l].notifications.denied);
      expect(out).not.toContain('<button');
      expect(out).not.toContain(messages[l].notifications.empty);
    }
  });
  it('gives each mounted view its own heading id', () => {
    const state = open().client.getState();
    const out = renderToString(
      <NextIntlClientProvider locale="en" messages={messages.en} timeZone="UTC">
        <UpdatesView state={state} onRetry={() => {}} />
        <UpdatesView state={state} onRetry={() => {}} />
      </NextIntlClientProvider>,
    );
    const ids = [...out.matchAll(/<h2 id="([^"]+)"/g)].map((m) => m[1]);
    expect(new Set(ids).size).toBe(2);
    for (const id of ids) expect(out).toContain(`aria-labelledby="${id}"`);
  });
  it('also drops direction marks and line separators from params', () => {
    const out = render('en', [started(), note('n1', 'c1.a', { params: { name: 'a‎b‏c؜d e f' } })]);
    expect(out).toContain('>abcdef</bdi>');
  });
  it('formats a whole-number count in the chosen digits and leaves other text alone', () => {
    const frames = (count: string) => [started(), note('n1', 'c1.a', { params: { count } })];
    expect(render('ar', frames('12'), { digits: 'arab' })).toContain('>١٢</bdi>');
    expect(render('en', frames('1200'))).toContain('>1,200</bdi>');
    expect(render('en', frames('12+'))).toContain('>12+</bdi>');
  });
  it('shows the empty and error states', () => {
    expect(render('en', [started()])).toContain(messages.en.notifications.empty);
    const err = render('en', [started(), { type: 'RUN_ERROR', message: 'x', code: 'y' }]);
    expect(err).toContain(messages.en.notifications.error);
    expect(err).toContain(messages.en.notifications.retry);
  });
  it('stands as far below the cards of Home as they stand from each other', () => {
    const css = (file: string) => readFileSync(join(__dirname, file), 'utf8').replace(/\s+/g, ' ');
    const [home, block] = [css('../components/home/Home.module.css'), css('UpdatesView.module.css')];
    const [narrow, wide] = [/\.home \{[^}]*? gap: ([^;]+);/, /48rem\) \{ \.home \{ gap: ([^;]+);/].map((r) => r.exec(home)![1]);
    expect(block).toMatch(new RegExp(`^\\.root \\{[^}]*margin-block-start: ${narrow!.replace(/[()]/g, '\\$&')};`));
    expect(block).toContain(`(min-width: 48rem) { .root { margin-block-start: ${wide}; } }`);
  });
});

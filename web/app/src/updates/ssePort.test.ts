// OPR-027: the SSE transport for the notification stream. Fetch is mocked; everything on the wire is untrusted.
import { describe, expect, it, vi } from 'vitest';
import { createUpdatesClient, type EndReason } from './client';
import { live, note, ping, started } from './fake';
import { createSsePort, UPDATES_PATH } from './ssePort';

const frame = (o: unknown) => `data: ${JSON.stringify(o)}\n\n`;
const sse = (chunks: string[], { status = 200, type = 'text/event-stream' } = {}) =>
  new Response(
    new ReadableStream({
      start(c) {
        chunks.forEach((s) => c.enqueue(new TextEncoder().encode(s)));
        c.close();
      },
    }),
    { status, headers: { 'content-type': type } },
  );
/** A stream that stays open until aborted. */
const hanging = (signal: AbortSignal, first: string[] = []) =>
  new Response(
    new ReadableStream({
      start(c) {
        first.forEach((s) => c.enqueue(new TextEncoder().encode(s)));
        signal.addEventListener('abort', () => c.error(new DOMException('aborted', 'AbortError')));
      },
    }),
    { status: 200, headers: { 'content-type': 'text/event-stream' } },
  );
const tick = () => new Promise((r) => setTimeout(r, 0));
const settle = async () => {
  for (let i = 0; i < 10; i++) await tick();
};

function openPort(fetchImpl: typeof fetch, cursor?: string) {
  const frames: unknown[] = [];
  const ends: EndReason[] = [];
  const port = createSsePort({ fetch: fetchImpl, locale: () => 'ar' });
  const close = port.open(cursor ? { surfaces: ['inbox'], cursor } : { surfaces: ['inbox'] }, {
    frame: (f) => frames.push(f),
    end: (r) => ends.push(r),
  });
  return { frames, ends, close };
}

describe('updates SSE port', () => {
  it('posts only surfaces and the cursor, with no token, tenant or role, same-origin only', async () => {
    const f = vi.fn(async () => sse([frame(started())]));
    openPort(f as unknown as typeof fetch, 'c1.abc');
    await settle();
    const [url, init] = f.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe(UPDATES_PATH);
    expect(JSON.parse(init.body as string)).toEqual({ surfaces: ['inbox'], cursor: 'c1.abc' });
    const headers = init.headers as Record<string, string>;
    expect(Object.keys(headers).map((k) => k.toLowerCase())).not.toContain('authorization');
    expect(headers['accept-language']).toBe('ar');
    expect(init).toMatchObject({ method: 'POST', credentials: 'same-origin', redirect: 'error', cache: 'no-store' });
  });

  it('refuses an absolute or protocol-relative url, so the session cookie never goes to another host', () => {
    for (const url of ['https://evil.test/v1/agent/updates', '//evil.test/x', 'v1/agent/updates', '/\\evil.test']) {
      expect(() => createSsePort({ url })).toThrow();
    }
  });

  it('passes each data frame through, drops malformed json, and ends finished after RUN_FINISHED', async () => {
    const f = async () => sse([frame(started()), 'data: {not json\n\n', frame(note('n1', 'c1.a')), frame({ type: 'RUN_FINISHED' })]);
    const { frames, ends } = openPort(f as unknown as typeof fetch);
    await settle();
    expect(frames).toHaveLength(3);
    expect(ends).toEqual(['finished']);
  });

  it('a stream that closes without RUN_FINISHED ends failed, never finished', async () => {
    const { ends } = openPort((async () => sse([frame(started()), frame(ping('c1.p'))])) as unknown as typeof fetch);
    await settle();
    expect(ends).toEqual(['failed']);
  });

  it.each([
    [401, undefined, 'denied'],
    [403, undefined, 'denied'],
    [400, 'c1.old', 'cursor_refused'],
    [400, undefined, 'failed'],
    [429, undefined, 'failed'],
    [500, undefined, 'failed'],
  ] as const)('maps HTTP %i (cursor %s) to %s and reads no frame', async (status, cursor, reason) => {
    const f = async () => sse([frame(started())], { status, type: 'application/json' });
    const { frames, ends } = openPort(f as unknown as typeof fetch, cursor);
    await settle();
    expect(frames).toEqual([]);
    expect(ends).toEqual([reason]);
  });

  it('a 200 that is not an event stream is refused', async () => {
    const { frames, ends } = openPort((async () => sse([frame(started())], { type: 'text/html' })) as unknown as typeof fetch);
    await settle();
    expect(frames).toEqual([]);
    expect(ends).toEqual(['failed']);
  });

  it('close aborts the request and reports nothing after it', async () => {
    let signal: AbortSignal | undefined;
    const f = async (_u: unknown, init: RequestInit) => {
      signal = init.signal!;
      return hanging(signal, [frame(started())]);
    };
    const { frames, ends, close } = openPort(f as unknown as typeof fetch);
    await settle();
    close();
    await settle();
    expect(signal?.aborted).toBe(true);
    expect(frames).toHaveLength(1);
    expect(ends).toEqual([]);
  });

  it('a silent stream times out as failed', async () => {
    vi.useFakeTimers();
    try {
      const f = async (_u: unknown, init: RequestInit) => hanging(init.signal!, [frame(started())]);
      const ends: EndReason[] = [];
      createSsePort({ fetch: f as unknown as typeof fetch, idleTimeoutMs: 1000 }).open({ surfaces: ['inbox'] }, { frame: () => {}, end: (r) => ends.push(r) });
      await vi.advanceTimersByTimeAsync(1500);
      expect(ends).toEqual(['failed']);
    } finally {
      vi.useRealTimers();
    }
  });

  it('a comment line keeps a slow stream open and is no frame', async () => {
    vi.useFakeTimers();
    try {
      let send: (text: string) => void = () => {};
      const body = new ReadableStream<Uint8Array>({
        start: (c) => {
          send = (text) => c.enqueue(new TextEncoder().encode(text));
        },
      });
      const f = async () => new Response(body, { status: 200, headers: { 'content-type': 'text/event-stream' } });
      const frames: unknown[] = [];
      const ends: EndReason[] = [];
      const close = createSsePort({ fetch: f as unknown as typeof fetch, idleTimeoutMs: 1000 }).open(
        { surfaces: ['inbox'] },
        { frame: (x) => frames.push(x), end: (r) => ends.push(r) },
      );
      await vi.advanceTimersByTimeAsync(0);
      send(frame(started()));
      for (let i = 0; i < 5; i += 1) {
        await vi.advanceTimersByTimeAsync(900);
        send(':\n\n');
      }
      await vi.advanceTimersByTimeAsync(900);
      expect(frames).toHaveLength(1);
      expect(ends).toEqual([]);
      close();
    } finally {
      vi.useRealTimers();
    }
  });

  it('reconnect sends the last cursor and a repeated item is shown once', async () => {
    const bodies: unknown[] = [];
    const replies = [
      [frame(started()), frame(note('n1', 'c1.a')), frame(live('c1.a')), frame({ type: 'RUN_FINISHED' })],
      [frame(started()), frame(note('n1', 'c1.a')), frame(note('n2', 'c1.b')), frame({ type: 'RUN_FINISHED' })],
    ];
    const f = async (_u: unknown, init: RequestInit) => {
      bodies.push(JSON.parse(init.body as string));
      return sse(replies[bodies.length - 1]);
    };
    const client = createUpdatesClient(createSsePort({ fetch: f as unknown as typeof fetch }), ['board']);
    client.connect();
    await settle();
    expect(client.getState().status).toBe('closed');
    client.connect();
    await settle();
    expect(bodies).toEqual([{ surfaces: ['board'] }, { surfaces: ['board'], cursor: 'c1.a' }]);
    expect(client.getState().items.map((i) => i.id)).toEqual(['n2', 'n1']);
    expect(client.getState().cursor).toBe('c1.b');
  });

  it('a refused cursor on reconnect clears what was shown and retries once without it', async () => {
    const bodies: unknown[] = [];
    const f = async (_u: unknown, init: RequestInit) => {
      bodies.push(JSON.parse(init.body as string));
      if (bodies.length === 1) return sse([frame(started()), frame(note('n1', 'c1.a')), frame({ type: 'RUN_FINISHED' })]);
      if (bodies.length === 2) return sse([], { status: 400, type: 'application/json' });
      return sse([frame(started())]);
    };
    const client = createUpdatesClient(createSsePort({ fetch: f as unknown as typeof fetch }), ['board']);
    client.connect();
    await settle();
    client.connect();
    await settle();
    expect(bodies).toEqual([{ surfaces: ['board'] }, { surfaces: ['board'], cursor: 'c1.a' }, { surfaces: ['board'] }]);
    expect(client.getState().items).toEqual([]);
  });

  it('a denied reconnect empties the screen', async () => {
    let n = 0;
    const f = async () => (++n === 1 ? sse([frame(started()), frame(note('n1', 'c1.a')), frame({ type: 'RUN_FINISHED' })]) : sse([], { status: 401, type: 'application/json' }));
    const client = createUpdatesClient(createSsePort({ fetch: f as unknown as typeof fetch }), ['board']);
    client.connect();
    await settle();
    client.connect();
    await settle();
    expect(client.getState()).toMatchObject({ status: 'denied', items: [], cursor: null });
  });
});

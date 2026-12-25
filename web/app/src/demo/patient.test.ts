// WEB-062: a page that finds the online demo busy asks again by itself. The service is a fake; no request leaves the test.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchReview, livePort } from '../approval/live';
import { tryOrder } from '../approval/tryOrder';
import { fetchDraft } from '../components/blueprint/LiveBlueprint';
import { demoLeave, demoNext, demoSignIn, WAIT_MS } from './api';
import { sendQuestion } from '../components/practice/AskPort';
import { approveItems, readCompany } from './company';
import { BUSY_GAPS, busyNow, MAKING_LIMIT, patientFetch } from './patient';

const live = { url: '', token: '', online: true };
const busy = () => new Response(JSON.stringify({ error: { code: 'busy' } }), { status: 429 });
let answers: Array<() => Response>;
beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal('fetch', vi.fn(async () => (answers.length > 1 ? answers.shift()! : answers[0]!)()));
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});
const after = async <T,>(p: Promise<T>) => {
  for (const gap of BUSY_GAPS) await vi.advanceTimersByTimeAsync(gap + 1);
  return p;
};

describe('a busy service', () => {
  it.each([
    ['the plan', () => fetchDraft(live)],
    ['the approval page', () => fetchReview(live)],
    ['the practice company', () => readCompany('practice', () => true)],
  ] as const)('%s: is asked again for half a minute, with the same request, and then no more', async (_name, read) => {
    answers = [busy];
    await after<unknown>(read());
    const calls = vi.mocked(fetch).mock.calls;
    expect(calls).toHaveLength(BUSY_GAPS.length + 1);
    for (const call of calls) expect(call).toEqual(calls[0]);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(calls).toHaveLength(BUSY_GAPS.length + 1);
  });
  it.each([
    ['a decision on the plan', () => livePort(live, () => '123456').decide({} as never)],
    ['an approval in the practice company', () => approveItems(['A'], 'd')],
    ['the passcode', () => demoSignIn('x')],
    ['Start again', () => demoLeave('restart')],
    ['Sign out', () => demoLeave('sign-out')],
    ['a question', () => sendQuestion({ question: 'waiting' }, 'en')],
    ['a tried order', () => tryOrder(live, 'discount', '5')],
  ] as const)('%s: goes out once, and the page has its answer at once', async (_name, send) => {
    answers = [busy, () => new Response('{"ok":true}')];
    const said = await send();
    expect(said).not.toMatchObject({ ok: true });
    await vi.advanceTimersByTimeAsync(60_000);
    expect(fetch).toHaveBeenCalledTimes(1);
  });
  it('a decision that met it says that nothing was recorded', async () => {
    answers = [busy];
    expect(await livePort(live, () => '123456').decide({} as never)).toEqual({ ok: false, code: 'busy' });
  });
  it('waits as long as the answer names, and longer each time', async () => {
    expect([...BUSY_GAPS].sort((a, b) => a - b)).toEqual(BUSY_GAPS);
    answers = [() => new Response(JSON.stringify({ error: { code: 'busy' } }), { status: 429, headers: { 'Retry-After': '9' } }), busy, () => new Response('{}')];
    const read = patientFetch('/x', {});
    await vi.advanceTimersByTimeAsync(8900);
    expect(fetch).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(200);
    expect(fetch).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(BUSY_GAPS[1]! - 300);
    expect(fetch).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(300);
    expect((await read).status).toBe(200);
  });
  it('the next steps: also for the whole half minute, and a service that hangs is given up after its own time', async () => {
    answers = [...BUSY_GAPS.map(() => busy), () => new Response('{"steps":["plan"]}')];
    expect(BUSY_GAPS.reduce((a, b) => a + b)).toBeGreaterThan(WAIT_MS);
    await after(demoNext());
    expect(fetch).toHaveBeenCalledTimes(BUSY_GAPS.length + 1);
    expect(vi.getTimerCount()).toBe(0);
    vi.stubGlobal('fetch', vi.fn((_: string, init: RequestInit) => new Promise((_done, stop) => init.signal!.addEventListener('abort', () => stop(new Error('aborted'))))));
    const hangs = demoNext();
    await vi.advanceTimersByTimeAsync(WAIT_MS + 1);
    expect(await hangs).toEqual([]);
  });
  it('gives the first answer that is no such refusal', async () => {
    for (const refusals of [1, 2, 3]) {
      vi.mocked(fetch).mockClear();
      answers = [...Array<typeof busy>(refusals).fill(busy), () => new Response('{"ok":true}')];
      expect(await (await after(patientFetch('/x', {}))).json()).toEqual({ ok: true });
      expect(fetch).toHaveBeenCalledTimes(refusals + 1);
    }
    for (const [status, body] of [[429, '{"error":{"code":"daily_limit"}}'], [429, '<html>'], [500, '{"error":{"code":"busy"}}'], [200, '{}']] as const) {
      vi.mocked(fetch).mockClear();
      answers = [() => new Response(body, { status })];
      expect((await patientFetch('/x', {})).status).toBe(status);
      expect(fetch).toHaveBeenCalledTimes(1);
    }
  });
  it('stops waiting when the page is left', async () => {
    answers = [busy];
    const left = new AbortController();
    const asked = readCompany('figures', () => true, left.signal);
    await vi.advanceTimersByTimeAsync(10);
    left.abort();
    expect((await asked).kind).toBe('error');
    await vi.advanceTimersByTimeAsync(60_000);
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});

describe('a call that is no longer wanted', () => {
  it('goes out already stopped when its signal was aborted before it', async () => {
    const seen: boolean[] = [];
    vi.stubGlobal('fetch', vi.fn(async (_: string, init: RequestInit) => {
      seen.push(init.signal!.aborted);
      throw new Error('aborted');
    }));
    const gone = new AbortController();
    gone.abort();
    expect(await readCompany('tools', () => true, gone.signal)).toEqual({ kind: 'error' });
    expect(seen).toEqual([true]);
  });
  it('leaves no listener on the caller signal when it has its answer', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 200 })));
    const signal = new AbortController().signal;
    const added = vi.spyOn(signal, 'addEventListener');
    const removed = vi.spyOn(signal, 'removeEventListener');
    await readCompany('tools', () => true, signal);
    expect(added).toHaveBeenCalledOnce();
    expect(removed).toHaveBeenCalledWith('abort', added.mock.calls[0]![1]);
  });
});

describe('a company that is still being made', () => {
  const making = (after: string) => () => new Response(JSON.stringify({ error: { code: 'busy', making: true } }), { status: 429, headers: { 'Retry-After': after } });

  it('is asked for as the answer says, past the five gaps, and ends in the page', async () => {
    answers = [...Array<() => Response>(9).fill(making('2')), () => new Response('{"ok":true}')];
    const read = patientFetch('/x', {});
    await vi.advanceTimersByTimeAsync(10);
    expect(busyNow()).toBe('making');
    await vi.advanceTimersByTimeAsync(9 * 2000);
    expect((await read).status).toBe(200);
    expect(fetch).toHaveBeenCalledTimes(10);
    expect(busyNow()).toBeNull();
  });
  it('waits at least a second where the answer names nothing', async () => {
    answers = [making('0'), () => new Response('{}')];
    const read = patientFetch('/x', {});
    await vi.advanceTimersByTimeAsync(900);
    expect(fetch).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(200);
    expect((await read).status).toBe(200);
  });
  it('is given 180 seconds from the first question, then answers as a busy service does', async () => {
    expect(MAKING_LIMIT).toBe(180_000);
    answers = [making('15')];
    const read = patientFetch('/x', {});
    await vi.advanceTimersByTimeAsync(MAKING_LIMIT);
    expect((await read).status).toBe(429);
    expect(fetch).toHaveBeenCalledTimes(13);
    expect(busyNow()).toBeNull();
  });
  it('is said before a busy service when one request meets each', async () => {
    vi.stubGlobal('fetch', vi.fn(async (path: string) => (path === '/made' ? making('3')() : busy())));
    const left = new AbortController();
    const both = [patientFetch('/other', { signal: left.signal }), patientFetch('/made', { signal: left.signal })].map((p) => p.catch(() => null));
    await vi.advanceTimersByTimeAsync(10);
    expect(busyNow()).toBe('making');
    left.abort();
    await Promise.all(both);
    expect(busyNow()).toBeNull();
  });
  it('sends nothing but a reading again', async () => {
    answers = [making('1')];
    expect((await patientFetch('/x', { method: 'POST' })).status).toBe(429);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});

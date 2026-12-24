// WEB-062: a page that finds the online demo busy asks again by itself. The service is a fake; no request leaves the test.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchReview, livePort } from '../approval/live';
import { fetchDraft } from '../components/blueprint/LiveBlueprint';
import { demoNext } from './api';
import { approveItems, readCompany } from './company';
import { BUSY_MS, BUSY_TRIES, patientFetch } from './patient';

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
  for (let i = 0; i < BUSY_TRIES; i++) await vi.advanceTimersByTimeAsync(BUSY_MS + 1);
  return p;
};

describe('a busy service', () => {
  it.each([
    ['the plan', () => fetchDraft(live)],
    ['the approval page', () => fetchReview(live)],
    ['a decision', () => livePort(live, () => '123456').decide({} as never)],
    ['the next steps', () => demoNext()],
    ['the practice company', () => readCompany('practice', () => true)],
    ['an approval in it', () => approveItems(['A'], 'd')],
  ] as const)('%s: is asked again three times, with the same request, and then no more', async (_name, read) => {
    answers = [busy];
    await after<unknown>(read());
    const calls = vi.mocked(fetch).mock.calls;
    expect(calls).toHaveLength(4);
    for (const call of calls) expect(call).toEqual(calls[0]);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(calls).toHaveLength(4);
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

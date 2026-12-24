// WEB-062: a page that finds the online demo busy asks once more by itself. The service is a fake; no request leaves the test.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchReview, livePort } from '../approval/live';
import { tryOrder } from '../approval/tryOrder';
import { fetchDraft } from '../components/blueprint/LiveBlueprint';
import { demoNext } from './api';
import { approveItems, readCompany } from './company';
import { BUSY_MS, patientFetch } from './patient';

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
  await vi.advanceTimersByTimeAsync(BUSY_MS + 1);
  return p;
};

describe('a busy service', () => {
  it.each([
    ['the plan', () => fetchDraft(live)],
    ['the approval page', () => fetchReview(live)],
    ['a decision', () => livePort(live, () => '123456').decide({} as never)],
    ['a tried order', () => tryOrder(live, 'discount', '5')],
    ['the next steps', () => demoNext()],
    ['the practice company', () => readCompany('practice', () => true)],
    ['an approval in it', () => approveItems(['A'])],
  ] as const)('%s: is asked again once, with the same request, and no third time', async (_name, read) => {
    answers = [busy];
    await after<unknown>(read());
    const calls = vi.mocked(fetch).mock.calls;
    expect(calls).toHaveLength(2);
    expect(calls[1]).toEqual(calls[0]);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(calls).toHaveLength(2);
  });
  it('gives the second answer, and the first one when it was no such refusal', async () => {
    answers = [busy, () => new Response('{"ok":true}')];
    expect(await (await after(patientFetch('/x', {}))).json()).toEqual({ ok: true });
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

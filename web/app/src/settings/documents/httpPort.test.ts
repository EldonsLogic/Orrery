// WEB-009: the real adapter against the contract's own examples and codes (contracts/document-templates.*).
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { CHECK_PATH, CODES, SETTINGS_PATH, createHttpDocumentTemplatesPort } from './httpPort';
import { shownFooter } from './footer';
import { DEFAULT_TEMPLATES, FOOTER_MAX, LoadRefused, VERDICTS, footerLocaleOk, fromStored, isPrintable } from './port';

type Json = Record<string, unknown>;
const read = (path: string) => JSON.parse(readFileSync(new URL(`../../../../../contracts/${path}`, import.meta.url), 'utf-8')) as Json;
const example = (name: string) => read(`examples/document-templates-${name}.json`);
const DEFS = (read('document-templates.schema.json') as { $defs: Record<string, { maxLength?: number; properties: Record<string, { enum?: string[] }> }> }).$defs;
const STATE = example('state');

/** The state of the contract with another footer. */
const withFooter = (footerText: unknown) => {
  const settings = STATE.settings as { documentHeader: Json; logoAssetId: null };
  return { ...STATE, settings: { ...settings, documentHeader: { ...settings.documentHeader, footerText } } };
};

const answering = (status: number, body: unknown) => {
  const calls: Array<{ path: string; init: RequestInit }> = [];
  const fetch = (async (path: string, init: RequestInit) => {
    calls.push({ path, init });
    return new Response(typeof body === 'string' ? body : JSON.stringify(body), { status });
  }) as typeof globalThis.fetch;
  return { port: createHttpDocumentTemplatesPort({ fetch }), calls };
};

describe('the settings over HTTP', () => {
  it('reads the state of the contract', async () => {
    const { port, calls } = answering(200, STATE);
    expect(await port.load()).toEqual({ version: 3, mayChange: true, settings: fromStored(STATE.settings as never) });
    expect([calls[0]!.path, calls[0]!.init.method]).toEqual([SETTINGS_PATH, 'GET']);
  });
  it('sends exactly the save body of the contract: no company, person or role', async () => {
    const body = example('save');
    const { port, calls } = answering(200, { ...STATE, version: 4 });
    const r = await port.save(fromStored(body.settings as never), 3);
    expect(r).toMatchObject({ ok: true, saved: { version: 4 } });
    expect(JSON.parse(calls[0]!.init.body as string)).toEqual(body);
    expect(calls[0]!.init).toMatchObject({ method: 'POST', credentials: 'same-origin', redirect: 'error' });
  });
  it('knows every code of the contract', () => {
    expect([...CODES, 'bad_request', 'denied', 'other', 'rate_limited'].sort()).toEqual([...DEFS.error!.properties.code!.enum!].sort());
    expect([...VERDICTS]).toEqual(DEFS.checkAnswer!.properties.code!.enum);
  });
  it.each([
    [403, 'DTP-001', 'forbidden'], [409, 'DTP-002', 'conflict'], [422, 'DTP-003', 'invalid'], [422, 'DTP-004', 'logo'], [422, 'DTP-005', 'logoType'],
    [503, 'DTP-006', 'failed'], [401, 'denied', 'session'], [429, 'rate_limited', 'wait'], [500, 'other', 'failed'], [500, 'made up', 'failed'],
  ])('a save refused with %s %s is %s', async (status, code, shown) => {
    expect(await answering(status, { code }).port.save(DEFAULT_TEMPLATES, 0)).toEqual({ ok: false, code: shown });
  });
  it.each([
    ['another shape', { ok: true }], ['no JSON', 'hello'], ['a negative version', { ...STATE, version: -1 }], ['a right as text', { ...STATE, mayChange: 'true' }],
    ['an unknown key', { ...STATE, tenant: 't' }], ['a position outside the list', { ...STATE, settings: { documentHeader: { ...DEFAULT_TEMPLATES, logoPosition: 'left' }, logoAssetId: null } }],
    ['a footer that is no text', withFooter({ ar: 'نص', en: 5 })], ['a footer in a third language', withFooter({ ar: 'نص', en: 'Hello', fr: 'Bonjour' })],
  ])('refuses %s', async (_name, body) => {
    await expect(answering(200, body).port.load()).rejects.toMatchObject({ code: 'failed' });
    expect(await answering(200, body).port.save(DEFAULT_TEMPLATES, 0)).toEqual({ ok: false, code: 'failed' });
  });
  it('a footer the server accepts comes back whole and can be saved again: 150 emoji in each language', async () => {
    const footerText = { ar: '😀'.repeat(150), en: '🧾'.repeat(150) };
    const { port, calls } = answering(200, withFooter(footerText));
    const { settings } = await port.load();
    expect(settings.footerText).toEqual(footerText);
    expect(await port.save(settings, 3)).toMatchObject({ ok: true });
    expect(JSON.parse(calls[1]!.init.body as string).settings.documentHeader.footerText).toEqual(footerText);
  });
  it.each([
    ['too long', { ar: 'ن'.repeat(201), en: 'x'.repeat(5000) }], ['with a hidden character', { ar: 'نص', en: 'a\u202eb' }], ['in one language only', { ar: '', en: 'Hello' }],
  ])('a stored footer %s does not keep the page from loading', async (_name, footerText) => {
    expect(await answering(200, withFooter(footerText)).port.load()).toMatchObject({ version: 3, mayChange: true, settings: { logoPosition: 'center', footerText } });
  });
  it('an ended sign-in is told apart when reading', async () => {
    await expect(answering(401, { code: 'denied' }).port.load()).rejects.toEqual(new LoadRefused('session'));
  });
});

describe('the check before printing over HTTP', () => {
  const ask = (status: number, body: unknown) => answering(status, body).port.checkBuyerVat('INV-1');
  it('sends the body of the contract and hands every verdict over', async () => {
    const { port, calls } = answering(200, example('check-answer'));
    const body = example('check-request');
    expect(await port.checkBuyerVat(body.invoiceId as string)).toBe('missing');
    expect(calls[0]!.path).toBe(CHECK_PATH);
    expect(JSON.parse(calls[0]!.init.body as string)).toEqual(body);
    for (const code of VERDICTS) expect(await ask(200, { invoiceId: 'INV-1', allowed: isPrintable(code), code })).toBe(code);
  });
  it('an answer that contradicts itself, or is about another invoice, is no pass', async () => {
    expect(await ask(200, { invoiceId: 'INV-1', allowed: true, code: 'missing' })).toBe('unavailable');
    expect(await ask(200, { invoiceId: 'INV-1', allowed: false, code: 'ok' })).toBe('unavailable');
    expect(await ask(200, { invoiceId: 'INV-2', allowed: true, code: 'ok' })).toBe('unavailable');
    expect(await ask(200, { allowed: true, code: 'ok' })).toBe('unavailable');
  });
  it('a refusal has its reason, anything else is unavailable', async () => {
    expect(await ask(403, { code: 'DTP-007' })).toBe('not_found');
    expect(await ask(401, { code: 'denied' })).toBe('session');
    expect(await ask(429, {})).toBe('wait');
    expect(await ask(503, { code: 'DTP-006' })).toBe('unavailable');
  });
  it('a call that never ends is unavailable', async () => {
    const fetch = ((_: string, init: RequestInit) => new Promise((_r, reject) => init.signal!.addEventListener('abort', () => reject(new Error('aborted'))))) as unknown as typeof globalThis.fetch;
    expect(await createHttpDocumentTemplatesPort({ fetch, timeoutMs: 5 }).checkBuyerVat('INV-1')).toBe('unavailable');
  });
});

describe('a footer line passes or is refused as on the server, by the cases of the contract', () => {
  const { allowed, refused } = read('document-templates-conformance.json').footer as Record<'allowed' | 'refused', Record<string, string>>;
  it('has cases of both kinds', () => {
    expect(Object.keys(allowed).length).toBeGreaterThanOrEqual(12);
    expect(Object.keys(refused).length).toBeGreaterThanOrEqual(39);
  });
  it.each(Object.entries(allowed))('%s passes, and the preview shows it as typed', (_name, line) => {
    expect(footerLocaleOk(line)).toBe(true);
    expect(shownFooter(line)).toBe(line);
  });
  it.each(Object.entries(refused))('%s is refused', (_name, line) => expect(footerLocaleOk(line)).toBe(false));
  it('the preview marks what turns the text', () => expect(shownFooter('a\u202eb')).toBe('a<U+202E>b'));
});

it('a footer is one visible line, counted in characters as the contract and the server do', () => {
  expect(FOOTER_MAX).toBe(DEFS.footerLine!.maxLength);
  expect(footerLocaleOk('😀'.repeat(200))).toBe(true);
  expect(footerLocaleOk('😀'.repeat(201))).toBe(false);
  for (const ok of ['', 'Thank you', 'شكراً لتعاملكم معنا', 'x'.repeat(200)]) expect(footerLocaleOk(ok)).toBe(true);
  for (const bad of ['   ', 'two\nlines', 'a\tb', 'a\u202eb', 'a\u200bb', 'a\u00adb', '\ue000', 'x'.repeat(201), 5]) expect(footerLocaleOk(bad)).toBe(false);
});

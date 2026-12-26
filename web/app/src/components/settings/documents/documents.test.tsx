// WEB-009: server-render the document templates screen in both languages (same approach as branding.test.tsx; no jsdom).
import fs from 'node:fs';
import { describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../../../i18n';
import { fixtureBlueprint } from '../../../blueprint/fixture';
import { fixtureSession, type SessionClaims, type SessionState } from '../../../lib/session';
import { SessionProvider } from '../../shell/SessionProvider';
import { createDocumentTemplatesController } from '../../../settings/documents/controller';
import { canEditDocumentTemplates } from '../../../settings/documents/access';
import { BUYER_SAMPLES, BUYER_VAT_CODES, DEFAULT_TEMPLATES, LOCKED_REGIONS, SAVE_REFUSALS, TEMPLATE_KINDS, checkBuyerVat, checkTemplate, createFakeDocumentTemplatesPort, toStored, type DocumentTemplatesPort, type SaveResult } from '../../../settings/documents/port';
import { DocumentTemplatesEditor, DocumentTemplatesScreen } from './DocumentTemplatesScreen';

const ENGINE = new RegExp(['fra' + 'ppe', 'ERP' + 'Next'].join('|'), 'i');
const wrap = (locale: 'ar' | 'en', node: React.ReactNode) =>
  renderToString(
    <div dir={locale === 'ar' ? 'rtl' : 'ltr'}>
      <NextIntlClientProvider locale={locale} messages={messages[locale]}>
        {node}
      </NextIntlClientProvider>
    </div>,
  );
const opened = (settings = DEFAULT_TEMPLATES, mayChange = true) => ({ version: 0, mayChange, settings });
const view = (locale: 'ar' | 'en', kind?: (typeof TEMPLATE_KINDS)[number], initial = DEFAULT_TEMPLATES) =>
  wrap(locale, <DocumentTemplatesEditor port={createFakeDocumentTemplatesPort()} initial={opened(initial)} initialKind={kind} />);

describe('document templates screen', () => {
  it.each(['ar', 'en'] as const)('lists the three templates, locked regions and a preview (%s)', (l) => {
    const out = view(l);
    const t = messages[l].documents;
    expect(out.match(/<h1/g)).toHaveLength(1);
    for (const k of TEMPLATE_KINDS) expect(out).toContain(t.kinds[k]);
    expect(out).toContain(t.locked.title);
    expect(out).toContain(t.preview.title);
    expect(out).toContain(`dir="${l === 'ar' ? 'rtl' : 'ltr'}"`);
    expect(out).not.toMatch(ENGINE);
  });
  it('the Arabic screen uses no English catalogue text', () => {
    const out = view('ar');
    expect(out).not.toContain(messages.en.documents.title);
    expect(out).toContain(messages.ar.documents.title);
  });
  it.each(TEMPLATE_KINDS)('%s keeps the footer as a locked region, last, in the controls and in the preview', (kind) => {
    const regions = LOCKED_REGIONS[kind];
    expect(regions[regions.length - 1]).toBe('footer');
    const out = view('en', kind);
    expect(out.match(/data-locked-region=/g)?.length).toBe(regions.length * 2);
    expect(out.match(/data-locked-region="footer"/g)).toHaveLength(2);
    expect(out).toContain(messages.en.documents.locked.note);
  });
  it('the tenant footer text sits inside the locked footer region and follows the viewer language', () => {
    const initial = { ...DEFAULT_TEMPLATES, footerText: { ar: 'شكرا لتعاملكم', en: 'Thank you for your business' } };
    const en = view('en', 'quote', initial);
    const preview = en.slice(en.lastIndexOf('data-locked-region="footer"'));
    expect(preview).toContain('Thank you for your business');
    expect(preview).not.toContain('شكرا لتعاملكم');
    expect(view('ar', 'quote', initial)).toContain('شكرا لتعاملكم');
  });
  it('footer text is untrusted: markup and bidi overrides are shown as plain text', () => {
    const initial = { ...DEFAULT_TEMPLATES, footerText: { ar: 'x', en: '<script>x()</script>‮' } };
    const out = view('en', 'quote', initial);
    expect(out).not.toContain('<script>');
    expect(out).toContain('&lt;script&gt;x()&lt;/script&gt;&lt;U+202E&gt;</span>');
    expect(out).toContain(messages.en.documents.footer.invalid);
    expect(out).toMatch(/<button[^>]*disabled/);
  });
  it('an ordinary footer with a sign drawn as emoji is shown as typed, without an error', () => {
    const line = '\u2764\uFE0F Thank you, \u260E\uFE0F 011 000 0000';
    const out = view('en', 'quote', { ...DEFAULT_TEMPLATES, footerText: { ar: 'شكرا لتعاملكم', en: line } });
    expect(out.slice(out.lastIndexOf('data-locked-region="footer"'))).toContain(`>${line}</span>`);
    expect(out).not.toContain('U+FE0F');
    expect(out).not.toContain(messages.en.documents.footer.invalid);
  });
  it('a footer filled in one language only is flagged and cannot be saved', () => {
    const out = view('en', 'quote', { ...DEFAULT_TEMPLATES, footerText: { ar: '', en: 'Hello' } });
    expect(out).toContain(messages.en.documents.footer.both);
    expect(out).toMatch(/<button[^>]*disabled/);
  });
  it('shows loading and disables saving until stored settings load', () => {
    const out = wrap('en', <DocumentTemplatesEditor port={createFakeDocumentTemplatesPort()} initial={null} />);
    expect(out).toContain(messages.en.documents.loading);
    expect(out).toMatch(/<button[^>]*disabled/);
  });
});

describe('document templates colour use', () => {
  const css = fs.readFileSync(new URL('./DocumentTemplatesScreen.module.css', import.meta.url), 'utf8');
  it('never uses the accent token as a text colour (WCAG 1.4.3: it is for graphics only)', () => {
    expect(css).not.toMatch(/(^|[;{\s])color:\s*var\(--color-accent\)/);
    expect(css).not.toContain('--doc-accent');
  });
  it('has the screen colour pairs in the contrast check', async () => {
    const { PAIRS_ALL } = await import('../../../../../scripts/check-contrast.mjs');
    const ids = (PAIRS_ALL as { id: string; file: string }[]).filter((p) => p.file.includes('DocumentTemplatesScreen')).map((p) => p.id);
    expect(ids).toEqual(expect.arrayContaining(['doc-region-name/surface', 'doc-table-head', 'doc-rule/surface']));
  });
});

describe('document templates screen with a session', () => {
  const as = (tenantId: string, roles: string[]): SessionState =>
    fixtureSession.status === 'ready' ? { ...fixtureSession, claims: { ...fixtureSession.claims, tenantId, roles } } : fixtureSession;
  const mount = (session: SessionState, portFor?: (claims: SessionClaims) => ReturnType<typeof createFakeDocumentTemplatesPort>) =>
    renderToString(
      <NextIntlClientProvider locale="en" messages={messages.en}>
        <SessionProvider initial={session}>
          <DocumentTemplatesScreen portFor={portFor} />
        </SessionProvider>
      </NextIntlClientProvider>,
    );
  it('asks for a separate port per active workspace', () => {
    const asked: string[] = [];
    const portFor = (claims: SessionClaims) => (asked.push(claims.tenantId), createFakeDocumentTemplatesPort());
    for (const tenantId of ['tenant-fixture-a', 'tenant-fixture-b']) mount(as(tenantId, ['owner']), portFor);
    expect(asked).toEqual(['tenant-fixture-a', 'tenant-fixture-b']);
  });
  it('a person who may not change the settings reads them: every control is off and there is no save button', () => {
    const t = messages.en.documents;
    const footerText = { ar: 'شكرا لتعاملكم', en: 'Thank you for your business' };
    const out = wrap('en', <DocumentTemplatesEditor port={createFakeDocumentTemplatesPort()} initial={opened({ ...DEFAULT_TEMPLATES, footerText }, false)} />);
    expect(out).toContain(t.readOnly.title);
    expect(out).toContain('Thank you for your business');
    expect(out).not.toContain(`${t.save}</button>`);
    const settings = out.slice(out.indexOf(`aria-label="${t.settings}"`), out.indexOf('documents-locked'));
    const controls = settings.match(/<(input|select)[^>]*>/g)!;
    expect(controls).toHaveLength(5);
    for (const c of controls) expect(c).toContain('disabled');
  });
  it('an administrator gets the editor', () => {
    const out = mount(as('tenant-fixture-a', ['owner']), () => createFakeDocumentTemplatesPort());
    expect(out).toContain(messages.en.documents.locked.title);
    expect(out).not.toContain(messages.en.documents.readOnly.title);
  });
});

describe('document templates access, port and controller', () => {
  it('only an administrator role may edit (deny by default)', () => {
    expect(canEditDocumentTemplates(fixtureBlueprint, { roleIds: ['owner'] })).toBe(true);
    expect(canEditDocumentTemplates(fixtureBlueprint, { roleIds: ['sales_rep'] })).toBe(false);
    expect(canEditDocumentTemplates(fixtureBlueprint, { roleIds: [] })).toBe(false);
  });
  it('checkTemplate matches the contract: known position, boolean flag, bilingual plain footer', () => {
    expect(checkTemplate(DEFAULT_TEMPLATES)).toBe(true);
    expect(checkTemplate({ ...DEFAULT_TEMPLATES, footerText: { ar: 'مرحبا', en: 'Hello' } })).toBe(true);
    expect(checkTemplate({ ...DEFAULT_TEMPLATES, logoPosition: 'left' as never })).toBe(false);
    expect(checkTemplate({ ...DEFAULT_TEMPLATES, accentOnDocuments: 'red' as never })).toBe(false);
    expect(checkTemplate({ ...DEFAULT_TEMPLATES, footerText: { ar: '', en: 'Hello' } })).toBe(false);
    expect(checkTemplate({ ...DEFAULT_TEMPLATES, footerText: { ar: 'a', en: 'a'.repeat(201) } })).toBe(false);
    expect(checkTemplate({ ...DEFAULT_TEMPLATES, footerText: { ar: 'x', en: 'x‮y' } })).toBe(false);
    expect(checkTemplate({ ...DEFAULT_TEMPLATES, footerText: undefined as never })).toBe(false);
  });
  it('the fake port saves valid settings and refuses invalid ones', async () => {
    const port = createFakeDocumentTemplatesPort();
    expect(await port.save(DEFAULT_TEMPLATES, 0)).toEqual({ ok: true, saved: { version: 1, mayChange: true, settings: DEFAULT_TEMPLATES } });
    expect(port.saved).toHaveLength(1);
    const bad = { ...DEFAULT_TEMPLATES, footerText: { ar: 'a', en: 'a'.repeat(500) } };
    expect(await port.save(bad, 1)).toEqual({ ok: false, code: 'invalid' });
  });
  it('edits the settings and saves them through the port', async () => {
    const port = createFakeDocumentTemplatesPort();
    const c = createDocumentTemplatesController(port, opened());
    c.attach();
    c.edit({ logoPosition: 'center', accentOnDocuments: true });
    expect(c.get().settings).toMatchObject({ logoPosition: 'center', accentOnDocuments: true });
    await c.save();
    expect(c.get().status).toBe('saved');
    expect(port.saved[0]?.documentHeader.logoPosition).toBe('center');
    expect(c.get().version).toBe(1);
  });
  it('a result arriving after detach is dropped', async () => {
    let done: (r: SaveResult) => void = () => {};
    const port = { ...createFakeDocumentTemplatesPort(), save: () => new Promise<SaveResult>((r) => (done = r)) };
    const c = createDocumentTemplatesController(port, opened());
    const off = c.attach();
    const p = c.save();
    off();
    done({ ok: true, saved: opened() });
    await p;
    expect(c.get().status).toBe('saving');
  });
  it('does not allow edits before load, and a failed load keeps saving off', async () => {
    const port = { ...createFakeDocumentTemplatesPort(), load: () => Promise.reject(new Error('x')) };
    const c = createDocumentTemplatesController(port, null);
    c.attach();
    c.edit({ logoPosition: 'end' });
    expect(c.get().settings.logoPosition).toBe(DEFAULT_TEMPLATES.logoPosition);
    await new Promise((r) => setTimeout(r, 0));
    expect(c.get().loaded).toBe('failed');
    await c.save();
    expect(c.get().status).toBe('idle');
  });
});

describe('two people and one version', () => {
  const start = () => {
    const port = createFakeDocumentTemplatesPort();
    const c = createDocumentTemplatesController(port, opened());
    c.attach();
    return { port, c };
  };
  it('a save from an older version is refused, keeps what was typed, and the newest version can be loaded', async () => {
    const { port, c } = start();
    await port.save({ ...DEFAULT_TEMPLATES, logoPosition: 'end' }, 0); // somebody else
    c.edit({ logoPosition: 'center' });
    await c.save();
    expect(c.get()).toMatchObject({ status: 'conflict', version: 0, settings: { logoPosition: 'center' } });
    expect(port.saved).toHaveLength(1);
    c.reload();
    await new Promise((r) => setTimeout(r, 0));
    expect(c.get()).toMatchObject({ status: 'idle', loaded: 'ready', version: 1, settings: { logoPosition: 'end' } });
    c.edit({ logoPosition: 'center' });
    await c.save();
    expect(c.get()).toMatchObject({ status: 'saved', version: 2 });
  });
  it('typing during a save is kept and saved next, on the new version, and a second click sends nothing', async () => {
    const { port, c } = start();
    const first = c.save();
    c.edit({ logoPosition: 'end' });
    expect(c.get().status).toBe('saving');
    await c.save();
    await first;
    expect(c.get()).toMatchObject({ status: 'idle', version: 1, settings: { logoPosition: 'end' } });
    await c.save();
    expect(port.saved.map((s) => s.documentHeader.logoPosition)).toEqual(['start', 'end']);
  });
  it('a save that breaks off says so', async () => {
    const c = createDocumentTemplatesController({ ...createFakeDocumentTemplatesPort(), save: () => Promise.reject(new Error('down')) }, opened());
    c.attach();
    await c.save();
    expect(c.get().status).toBe('failed');
  });
  it('a person who may not change the settings edits and saves nothing', async () => {
    const port = createFakeDocumentTemplatesPort(undefined, false);
    const c = createDocumentTemplatesController(port, null);
    c.attach();
    await new Promise((r) => setTimeout(r, 0));
    c.edit({ logoPosition: 'end' });
    await c.save();
    expect(c.get()).toMatchObject({ loaded: 'ready', mayChange: false, status: 'idle', settings: { logoPosition: 'start' } });
    expect(await port.save(DEFAULT_TEMPLATES, 0)).toEqual({ ok: false, code: 'forbidden' });
    expect(port.saved).toEqual([]);
  });
});

describe('stored shape and accent scope', () => {
  it('omits footerText when both languages are empty and keeps it when filled', async () => {
    const header = { showLogo: true, logoPosition: 'start', showAddress: true, accentOnDocuments: false };
    expect(toStored(DEFAULT_TEMPLATES)).toEqual({ documentHeader: header, logoAssetId: null });
    expect(toStored({ ...DEFAULT_TEMPLATES, footerText: { ar: 'مرحبا', en: 'Hello' } }).documentHeader.footerText).toEqual({ ar: 'مرحبا', en: 'Hello' });
    const port = createFakeDocumentTemplatesPort({ ...DEFAULT_TEMPLATES, footerText: { ar: 'مرحبا', en: 'Hello' } });
    await port.save({ ...DEFAULT_TEMPLATES, logoPosition: 'end' }, 0);                 // footers cleared
    expect('footerText' in port.saved[0]!.documentHeader).toBe(false);
    expect((await port.load()).settings).toEqual({ ...DEFAULT_TEMPLATES, logoPosition: 'end' });
  });
  it('the accent never styles the locked lines of a tax invoice, only an eligible table header', () => {
    const on = { ...DEFAULT_TEMPLATES, accentOnDocuments: true };
    expect(view('en', 'tax_invoice', on)).toContain('data-accent="off"');
    expect(view('en', 'tax_invoice', on)).toContain(messages.en.documents.preview.accentLocked);
    for (const kind of ['quote', 'purchase_order'] as const) expect(view('en', kind, on)).toContain('data-accent="on"');
    expect(view('ar', 'tax_invoice', on)).toContain(messages.ar.documents.preview.accentLocked);
  });

  it('the buyer VAT number check refuses on the verdict code of the deterministic check, not on label text', async () => {
    const port = createFakeDocumentTemplatesPort();
    expect(await checkBuyerVat(port, 'valid')).toBe('ok');
    expect(await checkBuyerVat(port, 'missing')).toBe('missing');
    expect(await checkBuyerVat(port, 'invalid')).toBe('invalid');
    // A sample whose label reads "valid" still refuses when the check says so: the UI never reads the label.
    const lying = { ...port, checkBuyerVat: async () => 'invalid' } as unknown as DocumentTemplatesPort;
    expect(await checkBuyerVat(lying, 'valid')).toBe('invalid');
  });
  it('fails closed: a rejected, unknown or missing verdict never allows printing', async () => {
    const base = createFakeDocumentTemplatesPort();
    const mk = (f: () => Promise<unknown>) => ({ ...base, checkBuyerVat: f }) as unknown as DocumentTemplatesPort;
    expect(await checkBuyerVat(mk(async () => { throw new Error('x'); }), 'valid')).toBe('unavailable');
    expect(await checkBuyerVat(mk(async () => 'yes'), 'valid')).toBe('unavailable');
    expect(await checkBuyerVat(mk(async () => undefined), 'valid')).toBe('unavailable');
  });
  it.each(['ar', 'en'] as const)('the tax invoice preview offers the buyer check, other kinds do not (%s)', (l) => {
    const t = messages[l].documents.buyerVat;
    const out = view(l, 'tax_invoice');
    expect(out).toContain(t.title);
    for (const s of BUYER_SAMPLES) expect(out).toContain(t.samples[s]);
    for (const k of ['quote', 'purchase_order'] as const) expect(view(l, k)).not.toContain(t.title);
    expect(Object.keys(t.result).sort()).toEqual([...BUYER_VAT_CODES].sort());
    expect(Object.keys(messages[l].documents.errors).sort()).toEqual([...SAVE_REFUSALS].sort());
    expect(out).not.toMatch(ENGINE);
  });
  // A tripwire, not proof: it catches the usual ways to read or test a number in these two files. The real guard is that the UI only maps a code from the port (fail-closed tests above).
  it('the check keeps no tax logic in the UI: no number pattern, parsing or checksum in the screen or port', () => {
    const src = ['../../../settings/documents/port.ts', './DocumentTemplatesScreen.tsx'].map((f) => fs.readFileSync(new URL(f, import.meta.url), 'utf8')).join('\n');
    expect(src).not.toMatch(/\\d\{\d+\}|\.test\(|\.match\(|\.matchAll\(|\.exec\(|new RegExp|parseInt|parseFloat|Number\(|\.charCodeAt|\.padStart|checksum|modulo|luhn|%\s*\d+|\/\^?\[?\\d/i);
  });
});

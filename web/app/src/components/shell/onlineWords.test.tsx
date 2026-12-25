// @vitest-environment jsdom
// WEB-062: the sample pages of the online judge demo that read differently there: what they say after a button, and which
// countries and channels they name. The service is a fake; no request leaves the test.
import { readdirSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages, type Locale } from '../../i18n';
import { fixtureHomePort } from '../../home/port';
import { fixtureRequests } from '../../factory/fixture';
import { actionState } from '../../factory/model';
import { fixturePort } from '../../factory/port';
import { ReviewActions } from '../factory/ReviewActions';
import { Builder } from '../email-builder/Builder';
import { templates } from '../email-builder/fixture';
import { conversations } from '../inbox/fixture';
import { ConversationList } from '../inbox/InboxViews';
import { OutcomeAlert } from '../packpublish/PackDetail';
import { accessFor } from '../payroll/access';
import { ExportIndex } from '../payroll/ExportViews';
import { RecordPageScreen } from '../records/DemoScreens';
import { BrandingScreen } from '../settings/branding/BrandingScreen';
import { DocumentTemplatesScreen } from '../settings/documents/DocumentTemplatesScreen';
import { SessionProvider } from './SessionProvider';

vi.mock('next/navigation', () => ({ usePathname: () => '/', useSearchParams: () => new URLSearchParams(), useRouter: () => ({ push: () => undefined }), notFound: () => { throw new Error('not found'); } }));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const claims = { personId: 'demo', tenantId: 'demo', roles: ['owner'], mfaSatisfied: false, sessionVersion: 1 };
const session = { status: 'ready' as const, displayName: '', claims, memberships: [{ tenantId: 'demo', name: '', status: 'active' as const }] };
let root: Root | null = null;
let host: HTMLElement;
let fetched: ReturnType<typeof vi.fn>;

async function mount(node: ReactNode, locale: Locale = 'en') {
  act(() => root?.unmount());
  document.body.innerHTML = '';
  host = document.body.appendChild(document.createElement('div'));
  root = createRoot(host);
  await act(async () => root!.render(<NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">{node}</NextIntlClientProvider>));
  await act(async () => new Promise((r) => setTimeout(r, 0)));
  return host;
}
beforeEach(() => {
  vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1');
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined }));
  vi.stubGlobal('scrollTo', () => undefined);
  fetched = vi.fn(async () => new Response('{"signedIn":true}', { status: 200 }));
  vi.stubGlobal('fetch', fetched);
});
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.innerHTML = '';
  localStorage.clear();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe('pages that read differently online', () => {
  // The group line above the page says whose data it is; the page adds nothing about "your" records and saves nothing.
  const online = async (node: ReactNode, locale: Locale = 'en') => mount(<SessionProvider initial={session}>{node}</SessionProvider>, locale);
  const press = (name: string) => act(async () => void [...host.querySelectorAll('button')].find((b) => b.textContent === name)!.click());
  const settle = () => act(async () => new Promise((r) => setTimeout(r, 20)));

  it('an import ends on what happened, in place of the dialog, and the focus is there', async () => {
    const m = messages.en.records;
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', ''); // the sample company; the judge's own records are in records/planData.test.tsx
    await online(<RecordPageScreen entityId="customer" page="import" />);
    const input = host.querySelector<HTMLInputElement>('input[type="file"]')!;
    Object.defineProperty(input, 'files', { value: [Object.assign(new File([''], 'c.csv', { type: 'text/csv' }), { text: async () => 'Customer name\nTest Co\n' })] });
    await act(async () => void input.dispatchEvent(new Event('change', { bubbles: true })));
    await settle();
    for (const name of [m.import.next, m.import.next, m.confirm.confirm]) await press(name);
    await settle();
    expect(document.querySelector('[role="dialog"], [role="alertdialog"]')).toBeNull();
    expect(document.activeElement!.textContent).toBe(m.form.result.waiting_for_gateway);
    expect(fetched).not.toHaveBeenCalled();
  });
  it.each(['en', 'ar'] as const)('saving a sample setting says that nothing was saved (%s)', async (locale) => {
    const m = messages[locale];
    for (const [node, words] of [[<BrandingScreen key="b" />, m.branding], [<DocumentTemplatesScreen key="d" />, m.documents]] as const) {
      await online(node, locale);
      await settle();
      await press(words.save);
      await settle();
      expect(host.textContent).toContain(m.shell.group.notSaved);
      expect(host.textContent).not.toContain(words.saved);
    }
  });
  it.each(['en', 'ar'] as const)('the tab icon takes the sample company\'s letter (%s)', async (locale) => {
    await online(<BrandingScreen />, locale);
    await settle();
    const f = messages[locale].branding.favicon;
    expect(host.textContent).toContain(f.title);
    expect(host.textContent).not.toContain(f.noLetter);
  });
  it.each(['en', 'ar'] as const)('a staff decision is not sent, and says so without our internal words (%s)', async (locale) => {
    const f = messages[locale].console.factory;
    const c = f.actions;
    const reviewer = { staffId: 'staff-reviewer-9', roles: ['owner'] as const };
    await mount(<ReviewActions record={fixtureRequests.find((r) => actionState(r, reviewer, 'reject', 1).enabled)!} reviewer={reviewer} minTenants={1} port={fixturePort} onDone={() => undefined} />, locale);
    await press(c.reject);
    expect(host.textContent).toContain(f.stepUp.demoBody);
    expect(host.textContent).not.toMatch(/ADR-|MFA/);
    expect(f.stepUp.demoBody).toContain({ en: 'That check is not connected to this screen yet.', ar: 'هذا التحقق غير موصول بهذه الشاشة بعد.' }[locale]); // as the normal build says, ADR-0047
    await press(f.stepUp.demoConfirm);
    await settle();
    expect(host.textContent).toContain(messages[locale].shell.group.notSaved);
    expect(host.textContent).not.toContain(c.refusedTitle);
  });
  it.each(['en', 'ar'] as const)('a sample sign-off, a sample version and a sample campaign say that nothing was saved (%s)', async (locale) => {
    const m = messages[locale];
    for (const kind of ['signed', 'published'] as const) {
      await mount(<OutcomeAlert outcome={{ kind }} />, locale);
      expect(host.textContent).toBe(m.shell.group.notSaved);
    }
    await mount(<OutcomeAlert outcome={{ kind: 'error', code: 'unavailable' }} />, locale);
    expect(host.textContent).toContain(m.console.packs.errors.unavailable);
    const send = m.emailBuilder.send;
    await mount(<Builder initial={templates[0]!} userName="Sample Person" roleIds={['owner']} />, locale);
    await press(m.emailBuilder.step.send);
    for (const [label, value] of [[send.segment, 'contacts_with_mobile'], [send.date, '2099-01-04'], [send.time, '11:00']] as const) {
      const field = document.getElementById([...host.querySelectorAll('label')].find((l) => l.textContent === label)!.htmlFor)!;
      const list = field.tagName === 'SELECT';
      await act(async () => {
        Object.getOwnPropertyDescriptor((list ? HTMLSelectElement : HTMLInputElement).prototype, 'value')!.set!.call(field, value);
        field.dispatchEvent(new Event(list ? 'change' : 'input', { bubbles: true }));
      });
    }
    await press(send.request);
    expect(host.textContent).toContain(send.cancel);
    expect(host.textContent).toContain(m.shell.group.notSaved);
    expect(host.textContent).not.toContain(send.requested);
  });
  it.each(['en', 'ar'] as const)('the sample pages say which countries and channels they have, and announce nothing for later (%s)', async (locale) => {
    const m = messages[locale];
    await mount(<ExportIndex access={accessFor(['owner'])} />, locale);
    const tiles = [...host.querySelectorAll('article')].map((x) => x.querySelector('a')?.getAttribute('href')?.split('/').filter(Boolean).at(-1));
    const pages = readdirSync(join(__dirname, '../../app/(app)/payroll/exports'), { withFileTypes: true }).filter((f) => f.isDirectory()).map((f) => f.name);
    expect(pages.length).toBeGreaterThan(1);
    expect(tiles.sort()).toEqual(pages.sort()); // one for every file that has a page, and each one opens it
    await mount(<ConversationList allowed rows={conversations} />, locale);
    expect(host.textContent).toContain(m.inbox.sampleNotice);
    expect(host.textContent).not.toContain(m.inbox.instagram);
    expect(host.textContent).toContain(m.inbox.demoChannels);
    await online(<DocumentTemplatesScreen />, locale);
    await settle();
    expect(host.textContent).not.toContain(m.documents.buyerVat.note);
  });
  it('the staff console says customers, in both languages', () => {
    expect(JSON.stringify(Object.values(messages.ar.console))).not.toContain('مستأجر');
    const words = (o: object): string[] => Object.values(o).flatMap((v) => (typeof v === 'string' ? [v.replace(/\{[^{}]*\}/g, '')] : words(v as object)));
    expect(words(messages.en.console).filter((w) => /tenant/i.test(w))).toEqual([]);
  });
  it('keeps the sample companies only without the switch', async () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    expect(await fixtureHomePort.overview(claims)).toBeNull();
  });
});

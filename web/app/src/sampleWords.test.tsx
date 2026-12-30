// @vitest-environment jsdom
// WEB-062: the made-up records speak the language of the page (W11), and their days lie in the same weeks (W24).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import conversation from '../../../contracts/examples/connector-messaging-conversation-open.json';
import { messages, type Locale } from './i18n';
import { fixtureSession } from './lib/session';
import { reword } from './lib/reword';
import * as crm from './components/crm/fixture';
import { CrmScreen } from './components/crm/CrmScreens';
import * as marketing from './components/marketing/fixture';
import { MarketingScreen } from './components/marketing/MarketingScreens';
import * as inbox from './components/inbox/fixture';
import { InboxScreen } from './components/inbox/InboxScreens';
import { projectsFixture } from './components/projects/fixture';
import { fixtureData as consoleData, FIXTURE_NOW } from './console/fixture';
import { ConsoleProvider } from './components/console/ConsoleProvider';
import { GrantsScreen } from './components/console/GrantsScreen';
import { TenantList } from './components/console/TenantList';
import * as factory from './factory/fixture';
import { FactoryScreen } from './components/factory/FactoryScreen';
import { SessionProvider } from './components/shell/SessionProvider';

vi.mock('next/navigation', () => ({ usePathname: () => '/', useSearchParams: () => new URLSearchParams(), useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), notFound: vi.fn() }));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const ARABIC = /[\u0600-\u06ff]/;
const samples = {
  crm: crm.sampleFor,
  marketing: marketing.sampleFor,
  inbox: inbox.sampleFor,
  console: (l: string) => consoleData(FIXTURE_NOW, l),
  factory: factory.sampleFor,
};
/** Every string of a sample with its place, as `opportunities.0.title`. */
const strings = (o: unknown, at = ''): Array<[string, string]> =>
  typeof o === 'string' ? [[at, o]]
  : o === null || typeof o !== 'object' ? []
  : Object.entries(o).flatMap(([k, v]) => strings(v, at ? `${at}.${k}` : k));
// The fields a reader meets as words; the rest are ids, codes, times and figures.
const WORDED = /\.(name|title|customer|contact|campaign|subject|text|reason|rationale|summary)$|^contactNames\.|manifest\.description$/;
// The subject of an audit line is an id, a field's name and the reason of a decision or a warning are codes, and the hostile request keeps its hostile words.
const worded = (sample: unknown) => strings(sample).filter(([at, text]) => WORDED.test(at) && !/^audit\.|\.fields\.|detail\.reason$|decision\.reason$|warnings\.items\.\d+\.reason$/.test(at) && !/<script|Ignore all rules/.test(text));

let root: Root | null = null;
let host: HTMLElement;
const draw = async (node: ReactNode, l: Locale) => {
  if (!root) root = createRoot((host = document.body.appendChild(document.createElement('div'))));
  await act(async () => root!.render(<NextIntlClientProvider locale={l} messages={messages[l]} timeZone="UTC">{node}</NextIntlClientProvider>));
  await act(async () => new Promise((r) => setTimeout(r, 0)));
  return host.textContent!;
};
beforeEach(() => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined }));
});
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.innerHTML = '';
  vi.unstubAllGlobals();
});

describe('W11: the words of the made-up records', () => {
  it.each(Object.keys(samples) as Array<keyof typeof samples>)('are all Arabic for an Arabic reader: %s', (name) => {
    const said = worded(samples[name]('ar'));
    expect(said.length).toBeGreaterThan(5);
    expect(said.filter(([, text]) => !ARABIC.test(text))).toEqual([]);
  });
  it.each(Object.keys(samples) as Array<keyof typeof samples>)('change nothing but the words: %s', (name) => {
    const [en, ar] = (['en', 'ar'] as const).map((l) => strings(samples[name](l)));
    expect(ar!.map(([at]) => at)).toEqual(en!.map(([at]) => at));
    const changed = en!.filter(([, text], i) => ar![i]![1] !== text).map(([at]) => at);
    expect(changed.filter((at) => !WORDED.test(at))).toEqual([]);
  });
  it.each(Object.keys(samples) as Array<keyof typeof samples>)('keep two names apart that are two names: %s', (name) => {
    const [en, ar] = (['en', 'ar'] as const).map((l) => worded(samples[name](l)).map(([, text]) => text));
    expect(new Set(ar).size).toBe(new Set(en).size);
  });
  it('are replaced whole, never inside other words or by an inherited key', () => {
    expect(reword({ a: ['STOP', 'STOP it', 'constructor'], n: 5, none: null }, { STOP: 'x' })).toEqual({ a: ['x', 'STOP it', 'constructor'], n: 5, none: null });
  });

  if (fixtureSession.status !== 'ready') throw new Error('fixture session');
  const session = { ...fixtureSession, claims: { ...fixtureSession.claims, roles: ['owner'] } };
  const asOwner = (node: ReactNode) => <SessionProvider initial={session}>{node}</SessionProvider>;
  const asStaff = (node: ReactNode) => <ConsoleProvider assumeAudited>{node}</ConsoleProvider>;
  it.each([
    ['the pipeline', () => asOwner(<CrmScreen view="pipeline" />), 'Annual supply agreement', 'اتفاقية توريد سنوية'],
    ['a lead', () => asOwner(<CrmScreen view="lead" id="lead-1" />), 'Send the product list', 'إرسال قائمة المنتجات'],
    ['an opportunity', () => asOwner(<CrmScreen view="opportunity" id="opp-1" />), 'Agree the delivery schedule', 'الاتفاق على مواعيد التسليم'],
    ['the campaigns', () => asOwner(<MarketingScreen view="campaigns" />), 'Spring offer', 'عرض الربيع'],
    ['a campaign', () => asOwner(<MarketingScreen view="campaign" id="cmp-3" />), 'Monthly newsletter', 'النشرة الشهرية'],
    ['the consent list', () => asOwner(<MarketingScreen view="consent" />), 'Sample Planner', 'منسّق تجريبي'],
    ['the inbox', () => asOwner(<InboxScreen />), 'Sample Shop', 'متجر تجريبي'],
    ['a thread', () => asOwner(<InboxScreen id="conv_0001" />), 'Your order SO-0012 ships tomorrow.', 'سيُشحن طلبك SO-0012 غدًا.'],
    ['the companies', () => asStaff(<TenantList />), 'Test Logistics', 'الشركة التجريبية للخدمات اللوجستية'],
    ['support access', () => asStaff(<GrantsScreen />), 'Review the failed import.', 'مراجعة عملية استيراد لم تنجح.'],
  ] as const)('reach %s, also when the language changes on the page', async (_name, page, en, ar) => {
    const first = await draw(page(), 'en');
    expect(first).toContain(en);
    expect(first).not.toContain(ar);
    const then = await draw(page(), 'ar');
    expect(then).toContain(ar);
    expect(then).not.toContain(en);
  });
  it('reach a component request', async () => {
    const open = async (l: Locale) => {
      const page = <ConsoleProvider assumeAudited><FactoryScreen /></ConsoleProvider>;
      await draw(page, l);
      await act(async () => host.querySelector<HTMLButtonElement>('ul button')?.click());
      return host.textContent!;
    };
    expect(await open('en')).toContain('Record and list visits.');
    const said = await open('ar');
    expect(said).toContain('تسجيل الزيارات وعرضها.');
    expect(said).not.toContain('Record and list visits.');
  });
  it.each(['en', 'ar'] as const)('name every person of a component request, the approvers among them (%s)', async (l) => {
    await draw(<ConsoleProvider assumeAudited><FactoryScreen /></ConsoleProvider>, l);
    const { people, factory: { summary } } = messages[l].console;
    const buttons = [...host.querySelectorAll<HTMLButtonElement>('ul button')];
    expect(buttons).toHaveLength(factory.fixtureRequests.length);
    for (const [i, button] of buttons.entries()) {
      await act(async () => button.click());
      expect(host.querySelector('article')!.textContent, factory.fixtureRequests[i]!.id).not.toMatch(/(staff|person)-fixture-\d/);
      const row = [...host.querySelectorAll('article dt')].find((dt) => dt.textContent === summary.approvals)!.nextElementSibling!;
      const by = (factory.fixtureRequests[i]!.approvals ?? []).map((a) => people[a.by as keyof typeof people]);
      expect([...row.querySelectorAll('span')].map((x) => x.textContent!.trim()).filter(Boolean)).toEqual(by);
    }
  });
  it('say what a made-up part does as a statement: no Arabic description opens with a question word', () => {
    const said = factory.sampleFor('ar').flatMap((r) => r.draft?.manifest.description ?? []);
    expect(said.length).toBeGreaterThan(5);
    expect(said.filter((text) => /^(من|ما|ماذا|متى|أين|أي|كم|هل|كيف|لماذا)\s/.test(text))).toEqual([]);
    expect(said).toContain('قائمة بمن استعار كل أداة ومنذ أي يوم.');  // for each tool the person, as in English
  });
});

describe('W24: the days of the made-up records', () => {
  const days = (o: unknown) => strings(o).map(([, text]) => text).filter((text) => /^\d{4}-\d{2}-\d{2}(T|$)/.test(text));
  it.each([
    ['sales', crm.sampleFor('en')],
    ['marketing', marketing.consentRecords],
    ['inbox', inbox.sampleFor('en')],
    ['projects', projectsFixture],
    ['component requests', factory.sampleFor('en')],
  ])('lie in November and December 2026: %s', (_name, sample) => {
    expect(days(sample).length).toBeGreaterThan(0);
    expect(days(sample).filter((day) => !/^2026-1[12]-/.test(day))).toEqual([]);
  });
  it('the inbox moves as a whole: the time a customer may be answered is as long as in the contract', () => {
    const { conversations, messages: moved } = inbox.sampleFor('en');
    const said = inbox.timeOf(inbox.threadOf('conv_0001', moved)[0]!);
    expect(Date.parse(conversations[0]!.windowOpenUntil!) - Date.parse(said)).toBe(Date.parse(conversation.windowOpenUntil) - Date.parse(conversation.lastInboundAt));
    expect(moved.map((m) => m.messageId)).toEqual(inbox.messages.map((m) => m.messageId));
  });
});

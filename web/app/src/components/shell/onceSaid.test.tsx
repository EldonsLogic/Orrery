// @vitest-environment jsdom
// WEB-062: each page of the demo's menu says exactly once that its data is made up: the page itself, or the line above it.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import ConsoleLayout from '../../app/(staff)/console/layout';
import { DemoArea } from '../../demo/DemoArea';
import { messages, type Locale } from '../../i18n';
import { demoPageOf, SAYS_ITSELF, saysItself } from '../../lib/demoPages';
import figures from '../../home/practiceParts.fixture.json';
import tools from '../../practice-tools/answers.fixture.json';
import { fixtureData } from '../../records/fixture/rows';
import reminders from '../practice/ReminderCard.fixture.json';
import built from '../practice/fixture.json';
import { Providers } from '../Providers';

const path = vi.hoisted(() => ({ now: '/home/' }));
const query = vi.hoisted(() => ({ now: '' }));
vi.mock('./BrandLockup', () => ({ BrandLockup: () => null })); // the build reads the logo file from its own folder
vi.mock('next/navigation', () => ({
  usePathname: () => path.now, useSearchParams: () => new URLSearchParams(query.now), useRouter: () => ({ push: () => undefined, replace: () => undefined }),
  notFound: () => { throw new Error('not found'); },
}));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const FILES = import.meta.glob<File>('../../app/(*)/**/page.tsx');
const records = {
  standIn: true, realSystemBuilt: false, planDigest: 'd1', currency: 'AED', period: ['2026-10-01', '2026-10-31'], entities: fixtureData.entities,
  workflows: fixtureData.workflows.map((w) => ({ ...w, states: w.states.map((s) => ({ ...s, waits: false })) })), tools: fixtureData.tools,
  roles: [{ id: 'owner', labels: { en: 'Owner', ar: 'المالك' } }], rows: { customer: [] },
};
const NAME = { en: 'Al Noor Trading', ar: 'النور للتجارة' };
const ANSWERS: Record<string, unknown> = {
  session: { signedIn: true }, company: { company: NAME }, practice: { ...built, held: built.held.map((h) => ({ ...h, against: null })), vatRegistered: true, approved: [] }, figures: figures.after, records, reminders: reminders.none_late,
  tools: tools.tools, accountant: tools.accountant, search: tools.search.owner,
};
let root: Root | null = null;
let refused = false; // the service has no approved plan of this visitor
let failed = false; // the service gives no answer to use

beforeEach(() => {
  vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1');
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined }));
  vi.stubGlobal('scrollTo', () => undefined);
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    const part = /^\/v1\/demo\/([a-z]+)/.exec(url)?.[1] ?? '';
    if (refused && part !== 'session') return new Response(JSON.stringify({ error: { code: 'not_approved' } }), { status: 409 });
    const body = failed && part !== 'session' ? undefined : ANSWERS[part];
    return new Response(JSON.stringify(body ?? {}), { status: body ? 200 : 500 });
  }));
});
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  refused = failed = false;
  query.now = '';
  document.body.innerHTML = '';
  localStorage.clear();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

type Params = Record<string, string>;
type File = { default: (p: { params: Promise<Params> }) => Promise<ReactNode> | ReactNode; generateStaticParams?: () => Params[] | Promise<Params[]> };

/** Every page of the demo that shows data of the practice company, of the sample company or of our own team: its file and one address. */
const pages = await Promise.all(Object.entries(FILES).map(async ([file, load]) => {
  const { generateStaticParams } = await load();
  const params = (await generateStaticParams?.())?.[0] ?? {};
  const at = file.replace(/^.*app\/\([a-z]+\)\/|\/?page\.tsx$/g, '').replace(/\[(\w+)\]/g, (_, name: string) => params[name] ?? '-');
  return { at, load, params, page: demoPageOf(at) };
}));
const shown = pages.filter(({ page }) => page?.ready && page.group && page.group !== 'plan');

async function open({ at, load, params }: (typeof pages)[number], locale: Locale) {
  path.now = `/${at}/`;
  const Page = (await load()).default;
  const made = Page.constructor.name === 'AsyncFunction' ? await Page({ params: Promise.resolve(params) }) : <PageOf page={Page} params={params} />;
  localStorage.setItem('platform.locale.v1', locale);
  const host = document.body.appendChild(document.createElement('div'));
  root = createRoot(host);
  const area = at.startsWith('console') ? <ConsoleLayout>{made}</ConsoleLayout> : <DemoArea brand={null}>{made}</DemoArea>;
  await act(async () => root!.render(<NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC"><Providers initialLocale={locale}>{area}</Providers></NextIntlClientProvider>));
  for (let i = 0; i < 6; i++) await act(async () => new Promise((r) => setTimeout(r, 0)));
  return host.querySelector('main')!;
}
function PageOf({ page: Page, params }: { page: File['default']; params: Params }) {
  return Page({ params: Promise.resolve(params) }) as ReactNode;
}

type Words = (typeof messages)['en'];
/** The line of each page that says it, by the address in SAYS_ITSELF. */
const OWN: Record<string, (m: Words) => string> = {
  practice: (m) => m.practice.intro, home: (m) => m.practiceHome.line, reports: (m) => m.practiceHome.line, 'departments/*': (m) => m.practiceHome.line, records: (m) => m.records.plan.intro,
  ask: (m) => m.practiceAsk.intro, search: (m) => m.demoSearch.intro,
  documents: (m) => m.demoDocuments.intro, files: (m) => m.demoFiles.intro, inbox: (m) => m.inbox.sampleNotice, connections: (m) => m.demoConnections.intro,
  crm: (m) => m.crm.sampleNotice, 'crm/leads': (m) => m.crm.sampleNotice, marketing: (m) => m.marketing.sampleNotice, 'marketing/consent': (m) => m.marketing.sampleNotice, 'marketing/segments': (m) => m.marketing.sampleNotice,
  'marketing/email': (m) => m.emailBuilder.sampleNotice, 'marketing/email/*': (m) => m.emailBuilder.sampleNotice, projects: (m) => m.projects.sampleNotice,
  manufacturing: (m) => m.manufacturing.sampleNotice, 'manufacturing/boms': (m) => m.manufacturing.sampleNotice, 'manufacturing/boms/*': (m) => m.manufacturing.sampleNotice, 'manufacturing/work-orders/*': (m) => m.manufacturing.sampleNotice, payroll: (m) => m.payroll.sampleNotice, 'payroll/exports/*': (m) => m.payroll.sampleNotice, 'payroll/runs/*': (m) => m.payroll.sampleNotice, 'payroll/runs/*/payslips/*': (m) => m.payroll.payslip.sample,
  'settings/users': (m) => m.settingsUsers.sample, 'console/components': (m) => m.console.factory.demoNote, 'console/packs': (m) => m.console.packs.sampleNote, 'console/controls': (m) => m.demoControls.intro,
};
/** Counts the elements whose text is `words`, whatever stands in place of `{…}`, or starts with them as a sentence. */
const count = (main: Element, words: string) => {
  const like = new RegExp(`^${words.replace(/<\/?\w+>/g, '').replace(/[.*+?^$()|[\]\\]/g, '\\$&').replace(/\{\w+\}/g, '.+')}(?: .*)?$`);
  const plain = (e: Element) => e.textContent!.replace(/[\u2066-\u2069]/g, '').trim();
  return [...main.querySelectorAll('*')].filter((e) => like.test(plain(e)) && ![...e.children].some((c) => like.test(plain(c)))).length;
};
/** The line that says whose data it is: the last one of the block above the page, under the bar and the words of a busy service. */
const lineOf = (main: Element) => main.firstElementChild!.lastElementChild!;
const LANGUAGES = ['en', 'ar'] as const;

describe('that the data is made up', () => {
  it('is known of every page that says it itself, and each of them is a page of the demo', () => {
    expect(Object.keys(OWN).sort()).toEqual([...SAYS_ITSELF].sort());
    for (const own of SAYS_ITSELF) expect(shown.some((p) => p.at.split('/').length === own.split('/').length && own.split('/').every((x, i) => x === '*' || x === p.at.split('/')[i])), own).toBe(true);
    expect(shown.length).toBeGreaterThan(45);
  });
  it.each(shown.flatMap((p) => LANGUAGES.map((l) => [p.at, l, p] as const)))('is said exactly once on %s (%s)', async (at, locale, p) => {
    const main = await open(p, locale);
    const m = messages[locale] as Words, group = p.page!.group as 'practice' | 'more' | 'team';
    main.querySelector('details')?.remove(); // the notice about the visitor's own words
    const own = Object.entries(OWN).find(([pattern]) => pattern.split('/').length === at.split('/').length && pattern.split('/').every((x, i) => x === '*' || x === at.split('/')[i]))?.[1];
    const frame = main.firstElementChild!, page = main.querySelector('main > :last-child')!;
    const full = m.shell.group.notice[group];
    expect(saysItself(at)).toBe(own !== undefined);
    expect([frame.textContent!.includes(full) ? 1 : 0, own ? count(page, own(m)) : 0], at).toEqual(own ? [0, 1] : [1, 0]);
    expect(frame.textContent).toContain(group === 'practice' ? NAME[locale] : m.shell.group.notice.short[group]); // whose data it is stands above every page
    if (group === 'practice') expect(main.textContent!.split(m.shell.group.notice.short.practice), 'no real system').toHaveLength(2); // once
    if (!own) for (const line of new Set(Object.values(OWN).map((o) => o(m)))) expect(count(page, line), line).toBe(0);
  });
  it('is said of the practice company by the service and by the line above in the same words, so that a page leaves out one of them', () => {
    const service = readFileSync(join(__dirname, '../../../../../services/studio/practice/build.py'), 'utf8');
    for (const l of LANGUAGES) expect(service).toContain(`"${l}": "${messages[l].shell.group.notice.practice}"`);
  });
  it.each(LANGUAGES)('is said by the line above in the list of one kind of record, and the line speaks of no records while no plan is approved (%s)', async (locale) => {
    const m = messages[locale] as Words;
    const home = shown.find((p) => p.at === 'home')!, records = shown.find((p) => p.at === 'records')!;
    query.now = 'type=customer';
    const list = await open(records, locale);
    expect(list.firstElementChild!.textContent).toContain(m.shell.group.notice.practice);
    query.now = '';
    act(() => root!.unmount());
    document.body.innerHTML = '';
    refused = true;
    for (const p of [home, shown.find((x) => x.at === 'approvals')!]) {
      const line = lineOf(await open(p, locale));
      expect(line.textContent, p.at).toBe(m.shell.group.notice.short.practice);
      act(() => root!.unmount());
      document.body.innerHTML = '';
    }
    refused = false;
    failed = true; // nobody knows whether there is a plan: the careful line
    const before = await open(home, locale);
    expect(lineOf(before).textContent).toBe(m.shell.group.notice.practice);
    expect(count(before, m.practiceHome.line)).toBe(0);
  });
});

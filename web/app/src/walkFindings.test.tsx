// @vitest-environment jsdom
// WEB-062: what a walk through the online demo found on its pages, one check for each finding.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { renderToString } from 'react-dom/server';
import { createTranslator, NextIntlClientProvider } from 'next-intl';
import { messages, type Locale } from './i18n';
import { fixtureReview } from './approval/fixture';
import type { ReviewModel, Section } from './approval/types';
import { fixtureBlueprint } from './blueprint/fixture';
import { buildBlueprintView } from './blueprint/summary';
import type { Blueprint } from './blueprint/types';
import { fixtureData as consoleData, FIXTURE_NOW } from './console/fixture';
import type { StaffClaims } from './console/types';
import { fixtureRequests } from './factory/fixture';
import { fixturePort as factoryPort } from './factory/port';
import { fixtureData as records } from './records/fixture/rows';
import { buildExportModel } from './records/exportModel';
import { RecordList } from './components/records/RecordList';
import practiceFixture from './components/practice/fixture.json';
import toolsFixture from './practice-tools/answers.fixture.json';
import { OwnerApprovalView } from './components/approval/OwnerApprovalView';
import { fakePort } from './approval/fixture';
import { BlueprintDocument } from './components/blueprint/BlueprintView';
import { AuditViewer } from './components/console/AuditViewer';
import { ConsoleProvider } from './components/console/ConsoleProvider';
import { GrantsScreen } from './components/console/GrantsScreen';
import { RequestDetail } from './components/factory/RequestDetail';
import { PlanOrigins } from './components/origins/PlanOrigins';
import { PracticeStates } from './components/practice/PracticeStates';
import { NextSteps } from './demo/NextSteps';
import { BuildSection } from './components/practice/BuildSection';
import { ImportWizard } from './components/records/ImportWizard';
import { Providers } from './components/Providers';
import { DemoSignIn } from './demo/DemoSignIn';
import { DemoNotice } from './demo/DemoArea';
import { patientFetch } from './demo/patient';
import { HomeView } from './components/shell/HomeView';
import { SessionProvider } from './components/shell/SessionProvider';
import { askDemo } from './components/practice/AskPort';
import { PracticeState } from './home/PracticeState';
import { ToolList } from './practice-tools/ToolList';

vi.mock('next/navigation', () => ({ usePathname: () => '/', useSearchParams: () => new URLSearchParams(), useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), notFound: vi.fn() }));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let host: HTMLElement;
const inIntl = (node: ReactNode, l: Locale) => (
  <NextIntlClientProvider locale={l} messages={messages[l]} timeZone="UTC">{node}</NextIntlClientProvider>
);
const html = (node: ReactNode, l: Locale = 'en') => {
  const box = document.createElement('div');
  box.innerHTML = renderToString(inIntl(node, l));
  return box;
};
const mount = async (node: ReactNode) => {
  host = document.body.appendChild(document.createElement('div'));
  root = createRoot(host);
  await act(async () => root!.render(node));
  await act(async () => new Promise((r) => setTimeout(r, 0)));
};
const css = (path: string) => readFileSync(join(process.cwd(), 'app/src', path), 'utf8');

beforeEach(() => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined }));
});
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.innerHTML = '';
  vi.restoreAllMocks();
  vi.useRealTimers();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe('F2: a link without a colour of its own', () => {
  it('takes the theme link colour, with no weight against a class', () => {
    expect(css('styles/foundation.css')).toMatch(/:where\(a:any-link\)\s*\{\s*color:\s*var\(--color-primary\);\s*\}/);
  });
});

describe('F4 and F11: the approval page', () => {
  const view = (country: string): ReviewModel => ({
    ...fixtureReview,
    sections: fixtureReview.sections.map((s): Section =>
      s.id === 'summary' ? { ...s, compliance: { ...s.compliance, country } }
      : s.id === 'cost' ? { id: 'cost', labelKey: s.labelKey, plannedKey: 'oa.cost.planned' }
      : s.id === 'gaps' ? { ...s, blocksProductionKey: 'oa.gaps.blocks_production' }
      : s),
  });
  const page = (country: string, l: Locale) => html(<OwnerApprovalView view={view(country)} port={fakePort()} />, l).textContent!;

  it.each(['en', 'ar'] as const)('says outside the UAE why the price is in dirhams, and converts nothing, in %s', (l) => {
    const t = messages[l].ownerApproval;
    for (const country of ['SA', 'EG', 'QA']) {
      expect(page(country, l)).toContain(t.ui.priceInDirhams);
      expect(page(country, l)).toContain(t.cost.planned);
    }
    expect(page('AE', l)).not.toContain(t.ui.priceInDirhams);
    // Beside the decision, in the part read before choosing, and in its own section.
    expect(page('SA', l).split(t.ui.priceInDirhams)).toHaveLength(3);
    expect(t.ui.priceInDirhams).not.toMatch(/\d/);
  });
  it.each(['en', 'ar'] as const)('says that the test month is in the practice system and what stays missing, in %s', (l) => {
    const t = messages[l].ownerApproval;
    expect(page('AE', l).split(t.ui.practiceOnly)).toHaveLength(3);
    // The same box says that the plan cannot go live: this sentence may not say what is missing once it is live.
    expect(t.ui.practiceOnly).toMatch(l === 'en' ? /before you go live\.$/ : /قبل التشغيل الفعلي\.$/);
    const covered = { ...view('AE'), sections: view('AE').sections.map((s) => (s.id === 'gaps' ? { ...s, blocksProductionKey: null } : s)) };
    expect(html(<OwnerApprovalView view={covered as ReviewModel} port={fakePort()} />, l).textContent).not.toContain(t.ui.practiceOnly);
  });
});

describe('F5 and F21: tax and calendar settings', () => {
  const bare = (): Blueprint => {
    const locale: Record<string, unknown> = { ...fixtureBlueprint.company.locale };
    for (const key of ['week', 'workingTime', 'fiscalYear', 'holidays']) delete locale[key];
    return { ...fixtureBlueprint, company: { ...fixtureBlueprint.company, locale: locale as Blueprint['company']['locale'] } };
  };
  const section = (bp: Blueprint, l: Locale) =>
    html(<BlueprintDocument view={buildBlueprintView(bp, { roleIds: ['owner'] }, l)} locale={l} />, l).querySelector('#bp-settings')!.closest('section')!.textContent!;

  it.each([
    ['en', 'Tax.', 'Tax, working week, working hours, and financial year.', 'No changes'],
    ['ar', 'الضريبة.', 'الضريبة وأسبوع العمل وساعات العمل والسنة المالية.', 'لا تعديلات'],
  ] as const)('the sentence names only what the plan states, in %s', (l, little, all, none) => {
    expect(section(bare(), l)).toContain(little);
    expect(section(bare(), l)).not.toContain(all);
    expect(section(bare(), l)).toContain(none);
    expect(section(fixtureBlueprint, l)).toContain(all);
    expect(section(bare(), l)).toContain(messages[l].blueprint.settings.notSet);
    expect(section(fixtureBlueprint, l)).not.toContain(messages[l].blueprint.settings.notSet);
  });
});

describe('F6: what the assistant may do', () => {
  it.each(['en', 'ar'] as const)('says that the asking is not built and that the actions are refused until it is, in %s', async (l) => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(toolsFixture.tools))));
    await mount(inIntl(<ToolList />, l));
    const t = messages[l].demoTools;
    const actions = toolsFixture.tools.types.flatMap((type) => type.actions);
    const n = (a: string) => String(actions.filter((x) => x.assistant === a).length);
    expect(host.textContent).toContain(t.needYes.replace('{assistant}', String(toolsFixture.tools.assistant)).replace('{reads}', n('reads')).replace('{asks}', n('asks')));
    expect(host.textContent).toContain(t.notAsked);
    expect(t.notAsked + t.says.asksNotAsked).not.toMatch(/would do|لنفّذها|لفعل/);
  });
  it('counts the same people-only actions as the practice company, in the same words', () => {
    const only = toolsFixture.tools.total - toolsFixture.tools.assistant;
    expect(practiceFixture.build.tools.needPerson).toBe(only);
    const out = html(<BuildSection data={practiceFixture as never} />).textContent;
    expect(out).toContain(`${only} only a person may do`);
    expect(messages.en.practice.build.tools).toBe(messages.en.demoTools.total); // the heading over that count
  });
});

describe('F7: the sign-in page of the demo', () => {
  it('has one language switch, before everything else the keyboard can reach', async () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1');
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ signedIn: false }))));
    await mount(<Providers><DemoSignIn brand={null} /></Providers>);
    const groups = [...host.querySelectorAll('[role="group"]')].filter((g) => g.textContent!.includes('English'));
    const heading = host.querySelector('h1')!;
    expect(groups).toHaveLength(2); // the switch and its one-button form for phones, once each
    for (const g of groups) expect(heading.compareDocumentPosition(g) & Node.DOCUMENT_POSITION_PRECEDING).toBeTruthy();
    const first = host.querySelector('a[href], button, input')!;
    expect(groups[0]!.contains(first)).toBe(true);
  });
  it('has the switch on the page that says the demo has ended too', async () => {
    localStorage.clear();
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1');
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ error: { code: 'ended' } }), { status: 401 })));
    await mount(<Providers><DemoSignIn brand={null} /></Providers>);
    const heading = host.querySelector('h1')!;
    expect([messages.en.demo.signIn.ended.title, messages.ar.demo.signIn.ended.title]).toContain(heading.textContent);
    const group = [...host.querySelectorAll('[role="group"]')].find((g) => g.textContent!.includes('English'))!;
    expect(heading.compareDocumentPosition(group) & Node.DOCUMENT_POSITION_PRECEDING).toBeTruthy();
  });
});

describe('F10 and F14: a phone', () => {
  it('keeps the reason of a file row above the bar at the foot of the screen', () => {
    expect(css('styles/foundation.css')).toContain('--dock-height');
    expect(css('components/shell/Shell.module.css')).toContain('var(--dock-height)');
    expect(css('components/samples/Samples.module.css')).toMatch(/\.why\s*\{[^}]*inset-block-end:\s*calc\(var\(--dock-height\) \+ var\(--space-1\)\)/);
  });
  it("paints the reason above the table's header, which would cover its first line", () => {
    const header = Math.max(...[...css('ui/Table.module.css').matchAll(/z-index: (\d+)/g)].map((m) => Number(m[1]))); // whatever the table holds up
    const card = /\n\.why\s*\{([^}]*)\}/.exec(css('components/samples/Samples.module.css'))![1]!;
    expect(Number(/z-index: (\d+)/.exec(card)?.[1])).toBeGreaterThan(Math.max(header, 6)); // 6: the highest of the table with its held columns
    expect(Number(/z-index: (\d+)/.exec(card)?.[1])).toBeLessThan(8); // 8: the lowest of the shell
  });
  it('names the other side on a card whose first link is empty (F13)', () => {
    // The same list with a first link column that holds nothing, as a payment to a supplier has no customer.
    const data = structuredClone(records);
    const order = data.entities.find((e) => e.id === 'sales_order')!;
    const link = order.fields.find((f) => f.type === 'link')!;
    (order.fields as typeof link[]).splice(order.fields.indexOf(link), 0, { ...link, id: 'agent', labels: { en: 'Agent', ar: 'الوكيل' } });
    const host = document.createElement('div');
    host.innerHTML = renderToString(<NextIntlClientProvider locale="en" messages={messages.en} timeZone="UTC"><RecordList data={data} entityId="sales_order" caller={{ roleIds: ['owner'] }} /></NextIntlClientProvider>);
    const names = [...host.querySelectorAll('[data-layout="cards"] li')].map((li) => li.textContent!);
    expect(names.length).toBeGreaterThan(0);
    const customers = data.rows['customer']!.map((r) => String(r['customer_name']));
    for (const card of names) expect(customers.some((n) => card.includes(n)), card).toBe(true);
  });
  it('writes a name on a card in full', () => {
    const rule = /\n\.cardTitle\s*\{([^}]*)\}/.exec(css('components/records/Records.module.css'))![1]!;
    expect(rule).not.toMatch(/ellipsis|nowrap|hidden/);
    expect(rule).toContain('overflow-wrap: anywhere');
  });
});

describe('F12: the staff pages', () => {
  const claims: StaffClaims = { realm: 'staff', staffId: 'staff-fixture-1', roles: ['owner', 'security', 'founder'], mfaSatisfied: true, sessionVersion: 1 };
  const staff = (node: ReactNode, l: Locale) => html(
    <ConsoleProvider claims={claims} currentSessionVersion={1} assumeAudited data={consoleData(FIXTURE_NOW)} now={FIXTURE_NOW}>{node}</ConsoleProvider>, l);

  it.each(['en', 'ar'] as const)('name the made-up people, and say in words why access was refused, in %s', (l) => {
    for (const page of [<GrantsScreen key="g" />, <AuditViewer key="a" />]) {
      const out = staff(page, l).textContent!;
      expect(out).not.toMatch(/fixture|IDN-\d/);
      expect(out).toContain(messages[l].console.people['staff-fixture-2']);
    }
    expect(staff(<AuditViewer />, l).textContent).toContain(messages[l].console.audit.codes['IDN-044']);
  });
  it.each(['en', 'ar'] as const)('describe a price list as a price list, and name the hidden-orders request without test words, in %s', (l) => {
    const record = fixtureRequests.find((r) => r.id === 'CR-2c3d4e5f60718293')!;
    const out = staff(<RequestDetail record={record} reviewer={{ staffId: 'staff-reviewer-9', roles: ['owner'] }} minTenants={2} port={factoryPort} locale={l} onDone={() => undefined} />, l).textContent!;
    expect(out).toContain('price of each item');
    expect(out).toContain('<U+XXXX>'); // the page's own note is read as words, not as a message key
    expect(out.match(/site visits|factory\.price_list|staff-fixture|agent-drafter/g)).toBeNull();
    expect(messages[l].console.factory.sample.need_1b2c3d4e).not.toMatch(/test|اختبار/i);
    // The component's own identifiers are what a reviewer approves; a role or a test file of another component is not.
    expect(out).not.toMatch(/sales_user|test_log|\.log\b/);
    const terms = [...staff(<RequestDetail record={record} reviewer={{ staffId: 'staff-reviewer-9', roles: ['owner'] }} minTenants={2} port={factoryPort} locale={l} onDone={() => undefined} />, l).querySelectorAll('dt')].map((d) => d.textContent);
    expect(terms).not.toContain(messages[l].console.factory.summary.need);
  });
  it('keeps the need and the component code of a request that is not a sample', () => {
    const record = fixtureRequests.find((r) => r.id === 'CR-2c3d4e5f60718293')!;
    const out = staff(<RequestDetail record={record} reviewer={{ staffId: 'staff-reviewer-9', roles: ['owner'] }} minTenants={2} port={{ ...factoryPort, sample: undefined }} locale="en" onDone={() => undefined} />, 'en').textContent!;
    expect(out).toContain('factory.price_list');
  });
});

describe('F15: e-invoicing on the approval page', () => {
  it.each(['en', 'ar'] as const)('uses two labels and an owner’s word for the test mode, in %s', (l) => {
    expect(messages[l].planOrigins.line.q_einvoice_environment).not.toBe(messages[l].ownerApproval.ui.eInvoicing);
    const out = html(<PlanOrigins origins={{ canCorrect: false, rows: [{ id: 'q_einvoice_environment', status: 'said', value: { en: 'Sandbox', ar: 'بيئة تجريبية' } }] }} />, l).textContent!;
    expect(out).toContain(messages[l].planOrigins.testMode);
    expect(out).not.toContain('Sandbox');
    const held = html(<PlanOrigins origins={{ canCorrect: false, rows: [{ id: 'q_einvoice_environment', status: 'held', value: { en: 'Sandbox', ar: 'بيئة تجريبية' } }] }} />, l).textContent!;
    expect(held).toContain(messages[l].planOrigins.testMode);
    expect(held).not.toContain('Sandbox');
  });
});

const choices = [
  { value: 'company', labels: { en: 'Company', ar: 'شركة' } },
  { value: 'person', labels: { en: 'Person', ar: 'فرد' } },
];
const withChoices = {
  ...records,
  entities: records.entities.map((e) => (e.id !== 'customer' ? e : { ...e, fields: [...e.fields,
    { id: 'customer_code', type: 'string', labels: { en: 'Customer code', ar: 'رمز العميل' } },
    { id: 'customer_type', type: 'select', labels: { en: 'Customer type', ar: 'نوع العميل' }, options: choices },
    { id: 'active', type: 'boolean', labels: { en: 'Active', ar: 'نشط' } },
  ] })),
  rows: { ...records.rows, customer: records.rows.customer!.map((r, i) => ({ ...r, customer_code: `K-${i}`, customer_type: 'company', active: i > 0 })) },
};

describe('F16: the last step of an import', () => {
  it.each(['en', 'ar'] as const)('says how many records will be added, in %s', async (l) => {
    await mount(inIntl(<ImportWizard data={records} entityId="customer" caller={{ roleIds: ['owner'] }} />, l));
    const fields = records.entities.find((e) => e.id === 'customer')!.fields;
    const t = messages[l].records.import;
    const csv = `${fields.map((f) => f.labels.en).join(',')}\n${fields.map((f) => (f.required ? 'Nile Traders' : '')).join(',')}\n`;
    const input = host.querySelector<HTMLInputElement>('input[type="file"]')!;
    Object.defineProperty(input, 'files', { value: [{ name: 'a.csv', type: 'text/csv', size: csv.length, text: async () => csv }] });
    await act(async () => { input.dispatchEvent(new Event('change', { bubbles: true })); });
    const press = async (name: string) => act(async () => [...host.querySelectorAll('button')].find((b) => b.textContent === name)!.click());
    await press(t.next);
    await press(t.next);
    const dialog = host.querySelector('[role="dialog"]')!.textContent!;
    expect(dialog).toContain(l === 'en' ? '1 record will be added.' : 'سيُضاف سجل واحد.');
    expect(dialog).not.toMatch(/0 to 1|من 0 إلى 1/);
    expect(dialog).not.toMatch(l === 'en' ? /skipped/ : /يُتخطى|تخطي/);
  });
  it.each(['en', 'ar'] as const)('says how many rows are skipped, which is what a person decides on, in %s', async (l) => {
    await mount(inIntl(<ImportWizard data={records} entityId="customer" caller={{ roleIds: ['owner'] }} />, l));
    const fields = records.entities.find((e) => e.id === 'customer')!.fields;
    const t = messages[l].records.import;
    const row = (name: string) => fields.map((f) => (f.required ? name : '')).join(',');
    const extra = fields.find((f) => !f.required && f.type === 'string')!;
    const csv = `${fields.map((f) => f.labels.en).join(',')}\n${row('Nile Traders')}\n${fields.map((f) => (f.id === extra.id ? 'x' : '')).join(',')}\n`;
    const input = host.querySelector<HTMLInputElement>('input[type="file"]')!;
    Object.defineProperty(input, 'files', { value: [{ name: 'a.csv', type: 'text/csv', size: csv.length, text: async () => csv }] });
    await act(async () => { input.dispatchEvent(new Event('change', { bubbles: true })); });
    const press = async (name: string) => act(async () => [...host.querySelectorAll('button')].find((b) => b.textContent === name)!.click());
    await press(t.next);
    await press(t.next);
    const dialog = host.querySelector('[role="dialog"]')!.textContent!;
    expect(dialog).toContain(l === 'en' ? '1 record will be added.' : 'سيُضاف سجل واحد.');
    expect(dialog).toContain(createTranslator({ locale: l, messages: messages[l], namespace: 'records.import' })('confirm.skips', { count: 1 }));
  });
});

describe('F17: an export', () => {
  it.each([['en', 'Yes', 'No', 'Company'], ['ar', 'نعم', 'لا', 'شركة']] as const)('writes what the screen writes, never a stored code, in %s', (l, yes, no, company) => {
    const model = buildExportModel(withChoices, 'customer', { roleIds: ['owner'] }, l, 'No.', { yes, no })!;
    expect(model.rows[0]).toEqual(expect.arrayContaining([company, no]));
    expect(model.rows[1]).toEqual(expect.arrayContaining([yes]));
    for (const stored of ['company', 'true', 'false']) expect(model.rows.flat()).not.toContain(stored);
    expect(model.headers).toContain('No.');
  });
  it('leaves out the number column where a field already holds the same', () => {
    const data = { ...withChoices, rows: { ...withChoices.rows, customer: withChoices.rows.customer.map((r) => ({ ...r, customer_code: r.id })) } };
    const model = buildExportModel(data, 'customer', { roleIds: ['owner'] }, 'en', 'No.', { yes: 'Yes', no: 'No' })!;
    expect(model.headers).not.toContain('No.');
    expect(model.rows[0]).toContain(records.rows.customer![0]!.id);
  });
});

describe('F20: the figure of orders', () => {
  it('says what it counts', () => {
    for (const l of ['en', 'ar'] as const) {
      // The figure leaves out the orders that wait, the list under it shows all, and none of them is in the books yet.
      for (const k of ['sales', 'purchasing'] as const) expect(messages[l].practiceHome.metrics[k].order_count).toMatch(l === 'en' ? /orders that can go ahead$/ : /يمكن المضي فيها$/);
    }
  });
});

describe('F22: a request refused as busy', () => {
  it.each(['en', 'ar'] as const)('says busy, not that the company did not load, in %s', (l) => {
    const out = html(<PracticeStates answer={{ kind: 'refused', again: true, message: { en: 'Wait.', ar: 'انتظر.' } }} retry={() => undefined} />, l).textContent!;
    expect(out).toContain(messages[l].practice.busy);
    expect(out).not.toContain(messages[l].practice.error.title);
  });
  it.each(['en', 'ar'] as const)('does not say "busy" twice over the sentence of the service, in %s', (l) => {
    expect(messages[l].practice.busy).not.toMatch(/busy|مشغول|مزدحم/);
  });
  it.each(['en', 'ar'] as const)('says so on Home, Reports and Departments too, in %s', (l) => {
    const out = html(<PracticeState state={{ kind: 'refused', again: true, message: { en: 'Wait.', ar: 'انتظر.' } }} retry={() => undefined} />, l).textContent!;
    expect(out).toContain(messages[l].practice.busy);
    expect(out).not.toContain(messages[l].practiceHome.failed);
  });
});

describe('F1: a company with no VAT number at hand', () => {
  it.each(['en', 'ar'] as const)('has a button that says so, in %s', async (l) => {
    const sent: string[] = [];
    const host = document.createElement('div');
    document.body.append(host);
    const root = createRoot(host);
    await act(async () => root.render(<NextIntlClientProvider locale={l} messages={messages[l]}><NextSteps steps={['no_number', 'usual']} onSend={(t) => sent.push(t)} /></NextIntlClientProvider>));
    const button = host.querySelectorAll('button')[0]!;
    const words = l === 'en' ? "I don't have it at hand" : 'ليس معي الآن';
    expect(button.textContent).toBe(words);
    await act(async () => button.click());
    expect(sent).toEqual([words]);
    act(() => root.unmount());
    host.remove();
  });
});

describe('F8: departments', () => {
  it.each(['en', 'ar'] as const)('counts the ones the plan holds, not the functions of the roles, in %s', (l) => {
    const plan: Blueprint = { ...fixtureBlueprint, locations: [...fixtureBlueprint.locations.filter((x) => x.kind !== 'department'), { id: 'dept_finance', kind: 'department', labels: { en: 'Finance department', ar: 'الإدارة المالية' } }] };
    const places = buildBlueprintView(plan, { roleIds: ['owner'] }, l).sections.find((s) => s.id === 'places');
    if (places?.id !== 'places') throw new Error('places');
    expect(places.departments).toEqual([{ id: 'dept_finance', label: l === 'en' ? 'Finance department' : 'الإدارة المالية' }]);
    expect(places.locations.map((x) => x.id)).not.toContain('dept_finance');
  });
});

describe('a company that is still being made', () => {
  it.each(['en', 'ar'] as const)('is what the line above the page says, in %s', async (l) => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1');
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ error: { code: 'busy', making: true } }), { status: 429, headers: { 'Retry-After': '1' } })));
    await mount(inIntl(<DemoNotice />, l));
    const left = new AbortController();
    let read!: Promise<unknown>;
    await act(async () => { read = patientFetch('/x', { signal: left.signal }).catch(() => null); await new Promise((r) => setTimeout(r, 0)); });
    expect(host.querySelector('[role="status"]')!.textContent).toContain(messages[l].demo.making);
    await act(async () => { left.abort(); await read; });
    expect(host.querySelector('[role="status"]')!.textContent).not.toContain(messages[l].demo.making);
  });
});

describe('waiting for a company, page by page', () => {
  const making = () => new Response(JSON.stringify({ error: { code: 'busy', making: true } }), { status: 429, headers: { 'Retry-After': '10' } });
  const session = { status: 'ready' as const, displayName: '', claims: { personId: 'demo', tenantId: 'demo', roles: ['owner'], mfaSatisfied: false, sessionVersion: 1 }, memberships: [] };

  it('Home stops asking when it is left', async () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1');
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const asked = vi.fn(async () => making());
    vi.stubGlobal('fetch', asked);
    vi.spyOn(Math, 'random').mockReturnValue(0);
    host = document.body.appendChild(document.createElement('div'));
    root = createRoot(host);
    await act(async () => root!.render(inIntl(<SessionProvider initial={session}><HomeView /></SessionProvider>, 'en')));
    await act(async () => void (await vi.advanceTimersByTimeAsync(100)));
    expect(asked).toHaveBeenCalledTimes(1);
    await act(async () => root!.render(inIntl(<p />, 'en')));
    await act(async () => void (await vi.advanceTimersByTimeAsync(60_000)));
    expect(asked).toHaveBeenCalledTimes(1);
    vi.useRealTimers();
  });
  it('a reading through the question port, as the reminders are, waits past its limit of one try', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    vi.spyOn(Math, 'random').mockReturnValue(0);
    let asked = 0;
    vi.stubGlobal('fetch', vi.fn(async () => (asked++ < 9 ? making() : new Response('{}'))));
    const read = askDemo('/v1/demo/reminders', (v): v is object => typeof v === 'object');
    await vi.advanceTimersByTimeAsync(90_000);
    expect((await read).kind).toBe('ready');
    vi.useRealTimers();
  });
});

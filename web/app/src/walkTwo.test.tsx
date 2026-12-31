// @vitest-environment jsdom
// WEB-062: what the second walk through the online demo found on its pages, one check for each finding (W6 to W25).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { renderToString } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import { messages, type Locale } from './i18n';
import { fakePort, fixtureReview } from './approval/fixture';
import type { ReviewModel, Section } from './approval/types';
import { fixtureBlueprint } from './blueprint/fixture';
import { numberText } from './blueprint/format';
import { buildBlueprintView } from './blueprint/summary';
import { buildAuditView } from './console/audit';
import { fixtureData as consoleData, FIXTURE_NOW } from './console/fixture';
import type { StaffClaims } from './console/types';
import { fixtureRequests } from './factory/fixture';
import { fixturePort } from './factory/port';
import { buildListModel } from './records/listModel';
import { linkedName } from './records/detailModel';
import { fixtureData as records } from './records/fixture/rows';
import { OwnerApprovalView } from './components/approval/OwnerApprovalView';
import { BlueprintDocument } from './components/blueprint/BlueprintView';
import { AuditViewer } from './components/console/AuditViewer';
import { ConsoleProvider } from './components/console/ConsoleProvider';
import { ConsoleShell } from './components/console/ConsoleShell';
import { Providers } from './components/Providers';
import { GrantBanner } from './components/console/GrantBanner';
import { GrantsScreen } from './components/console/GrantsScreen';
import { RequestDetail } from './components/factory/RequestDetail';
import marketingCss from './components/marketing/Marketing.module.css';
import { campaigns } from './components/marketing/fixture';
import { SessionProvider } from './components/shell/SessionProvider';
import { CampaignList } from './components/marketing/MarketingViews';
import { AskPanel } from './components/practice/AskPanel';
import { sendQuestion } from './components/practice/AskPort';
import askFixture from './components/practice/Ask.fixture.json';
import { WaitingCall } from './components/practice/WaitingCall';
import { ImportWizard } from './components/records/ImportWizard';
import { DayText, MoneyText } from './components/records/Cells';
import { RecordForm } from './components/records/RecordForm';
import { dayText } from './reports/format';

vi.mock('next/navigation', () => ({ usePathname: () => '/', useSearchParams: () => new URLSearchParams(), useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), notFound: vi.fn() }));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const BOTH = ['en', 'ar'] as const;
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
const draw = async (node: ReactNode) => {
  if (!root) root = createRoot((host = document.body.appendChild(document.createElement('div'))));
  await act(async () => root!.render(node));
  await act(async () => new Promise((r) => setTimeout(r, 0)));
};
const press = async (words: string) => {
  await act(async () => [...host.querySelectorAll('button')].find((b) => b.textContent === words)!.click());
  await act(async () => new Promise((r) => setTimeout(r, 0)));
};

beforeEach(() => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined }));
});
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.innerHTML = '';
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe('W6: a question asked while the company is still being made', () => {
  const making = () => new Response(JSON.stringify({ error: { code: 'busy', making: true } }), { status: 429, headers: { 'Retry-After': '1' } });
  it.each(BOTH)('says so, not that the demo is busy, and the button asks again, in %s', async (l) => {
    const t = messages[l].practiceAsk;
    const f = vi.fn(async () => making());
    vi.stubGlobal('fetch', f);
    await draw(inIntl(<AskPanel />, l));
    await press(t.questions.sales_month);
    expect(host.textContent).toContain(t.making);
    expect(host.textContent).not.toContain(t.busy);
    f.mockImplementation(async () => new Response(JSON.stringify(askFixture.sales)));
    await press(t.retry);
    expect(host.querySelector('article')).not.toBeNull();
  });
  it.each([[{ code: 'busy' }], [{ code: 'busy', making: 'yes' }]])('a service that is only busy is still called busy: %j', async (error) => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ error }), { status: 429 })));
    expect(await sendQuestion({ text: 'x' }, 'en')).toEqual({ kind: 'busy' });
  });
});

describe('W25: another language while an answer is on the page', () => {
  const answers = () => vi.fn(async (_: string, init: RequestInit) => new Response(JSON.stringify({ ...askFixture.sales, title: `${JSON.parse(String(init.body)).lang} title` })));
  it('brings the same answer in the new language, asked by its id so that no AI reads it again', async () => {
    const f = answers();
    vi.stubGlobal('fetch', f);
    await draw(inIntl(<AskPanel />, 'en'));
    await press(messages.en.practiceAsk.questions.sales_month);
    expect(host.querySelector('article')!.textContent).toContain('en title');
    await draw(inIntl(<AskPanel />, 'ar'));
    expect(host.querySelector('article')!.textContent).toContain('ar title');
    expect(JSON.parse(String(f.mock.calls[1]![1].body))).toEqual({ question: askFixture.sales.question, lang: 'ar' });
    await draw(inIntl(<AskPanel />, 'ar'));
    expect(f).toHaveBeenCalledTimes(2);
  });
  it('asks nothing when there is no answer on the page', async () => {
    const f = answers();
    vi.stubGlobal('fetch', f);
    await draw(inIntl(<AskPanel />, 'en'));
    await draw(inIntl(<AskPanel />, 'ar'));
    expect(f).not.toHaveBeenCalled();
  });
});

describe('W7: who granted access', () => {
  const claims: StaffClaims = { realm: 'staff', staffId: 'staff-fixture-1', roles: ['owner', 'security'], mfaSatisfied: true, sessionVersion: 1 };
  const page = (node: ReactNode, l: Locale, data = consoleData(FIXTURE_NOW), tenant?: string) => html(
    <ConsoleProvider claims={claims} currentSessionVersion={1} assumeAudited data={data} now={FIXTURE_NOW} initialTenantId={tenant}>{node}</ConsoleProvider>, l);
  const granted = (box: HTMLElement, l: Locale) => {
    const start = messages[l].console.audit.actions.granted_to.split('{')[0]!;
    return [...box.querySelectorAll('tbody tr')].map((r) => r.textContent!).filter((r) => r.includes(start));
  };
  it.each(BOTH)("names the customer's person as the one who did it, and the staff member as the one who got it, in %s", (l) => {
    const names = messages[l].console.people;
    const rows = granted(page(<AuditViewer />, l), l);
    expect(rows).toHaveLength(2);
    for (const [row, by] of [[rows[0]!, names['person-fixture-1']], [rows[1]!, names['person-fixture-2']]] as const) {
      expect(row).toContain(by);
      expect(row).toContain(messages[l].console.audit.actions.granted_to.replace('{name}', names['staff-fixture-1']));
      expect(row.split(names['staff-fixture-1'])).toHaveLength(2);
    }
  });
  it('names nobody when the grant is not there, and never the staff member', () => {
    const data = consoleData(FIXTURE_NOW);
    const rows = granted(page(<AuditViewer />, 'en', { ...data, grants: [] }), 'en');
    expect(rows).toHaveLength(2);
    for (const row of rows) expect(row.split(messages.en.console.people['staff-fixture-1'])).toHaveLength(2);
  });
  it('finds a granted access under the person who gave it, and a staff member with narrow rights still sees only their own', () => {
    const { audit, grants } = consoleData(FIXTURE_NOW);
    const by = (actor: string) => buildAuditView(audit, ['security'], 'x', { actor }, grants).map((e) => e.seq);
    expect(by('person-fixture-1')).toEqual([5]);
    expect(by('person-fixture-2')).toEqual([3, 2]);
    expect(by('staff-fixture-1')).toEqual([6, 4, 1]);
    expect(buildAuditView(audit, ['support'], 'staff-fixture-2', {}, grants).map((e) => e.seq)).toEqual([7]);
    expect(buildAuditView(audit, ['support'], 'person-fixture-1', {}, grants)).toEqual([]);
  });
  it.each(BOTH)('the list of people to choose from holds who approved, as the table does, in %s', (l) => {
    const names = messages[l].console.people;
    const people = [...page(<AuditViewer />, l).querySelectorAll('select')[1]!.options].map((o) => o.value);
    expect(people.slice(1).sort()).toEqual(['person-fixture-1', 'person-fixture-2', 'staff-fixture-1', 'staff-fixture-2']);
    expect(page(<AuditViewer />, l).querySelectorAll('select')[1]!.textContent).toContain(names['person-fixture-1']);
  });
  it('separates a list with the comma of the language (W23)', () => {
    const data = consoleData(FIXTURE_NOW);
    const scopes = (l: Locale) => [messages[l].console.scope.configuration, messages[l].console.scope.diagnostics] as const;
    const wide = { ...data, grants: data.grants.map((g) => ({ ...g, scope: ['configuration', 'diagnostics'] as const })) };
    for (const node of [<GrantsScreen key="g" />, <GrantBanner key="b" />]) {
      expect(page(node, 'en', wide, 'tenant-fixture-a').textContent).toContain(scopes('en').join(', '));
      expect(page(node, 'ar', wide, 'tenant-fixture-a').textContent).toContain(scopes('ar').join('، '));
    }
  });
  it.each([['en', ', '], ['ar', '، ']] as const)('and so do the roles of the team, a place of the plan, the choices of a field and the fields that stop an import, in %s', (l, comma) => {
    const roles = (['owner', 'security'] as const).map((r) => messages[l].console.roles[r]).join(comma);
    expect(page(<Providers initialLocale={l}><ConsoleShell>x</ConsoleShell></Providers>, l).textContent).toContain(roles);
    const place = buildBlueprintView(fixtureBlueprint, { roleIds: ['owner'] }, l);
    expect(html(<BlueprintDocument view={place} locale={l} />, l).textContent).toContain(`${comma}Riyadh`);
    const record = fixtureRequests.find((r) => r.need.ref === 'visit_log')!;
    const request = <RequestDetail record={record} reviewer={{ staffId: 'staff-reviewer-9', roles: ['owner'] }} minTenants={2} port={fixturePort} locale={l} onDone={() => undefined} />;
    expect(page(request, l).textContent).toContain(['done', 'follow_up'].join(comma));
    const shut = { ...records, entities: records.entities.map((e) => (e.id === 'customer' ? { ...e, fields: e.fields.map((f, i) => (i < 2 ? { ...f, type: 'link' as const, target: 'nowhere', required: true } : f)) } : e)) };
    const labels = records.entities.find((e) => e.id === 'customer')!.fields.slice(0, 2).map((f) => f.labels[l]);
    expect(html(<ImportWizard data={shut} entityId="customer" caller={{ roleIds: ['owner'] }} />, l).textContent).toContain(labels.join(comma));
    expect(numberText(['a', 'b'], l, 'western')).toBe(`a${comma}b`);
  });
});

describe('W8: a document that another record points to', () => {
  const order = records.entities.find((e) => e.kind === 'document')!;
  const text = { id: 'their_number', type: 'string', labels: { en: 'Their number', ar: 'رقمهم' } } as (typeof order.fields)[number];
  const from = records.entities.find((e) => e.id !== order.id && records.rows[e.id]?.length)!;
  const link = { id: 'about_order', type: 'link', target: order.id, labels: { en: 'About', ar: 'عن' } } as (typeof order.fields)[number];
  const id = records.rows[order.id]![0]!.id;
  const data = {
    ...records,
    entities: records.entities.map((e) => (e.id === order.id ? { ...e, fields: [text, ...e.fields.filter((f) => f.type !== 'string')] } : e.id === from.id ? { ...e, fields: [...e.fields, link] } : e)),
    rows: { ...records.rows, [order.id]: records.rows[order.id]!.map((r) => ({ ...r, their_number: 'SUP-001-1001' })), [from.id]: [{ ...records.rows[from.id]![0]!, about_order: id }] },
  };
  it('is named by our own number, in a list and on a record', () => {
    const cell = buildListModel(data, from.id, { roleIds: ['owner'] }, 'en')!.rows[0]!.cells.find((c) => c.columnId === 'about_order')!;
    expect(cell.text).toBe(id);
    expect(linkedName(data, order.id, id, { roleIds: ['owner'] })).toBeUndefined(); // the page then shows the number
  });
  it('a customer keeps the name', () => {
    const customer = records.rows.customer![0]!;
    expect(linkedName(records, 'customer', customer.id, { roleIds: ['owner'] })).toBe(customer.customer_name);
  });
});

describe('W10: nobody answers an approval', () => {
  const view = (escalateToRole: string): ReviewModel => ({
    ...fixtureReview,
    sections: fixtureReview.sections.map((s): Section => (s.id === 'summary' ? {
      ...s,
      items: [...s.items.filter((i) => i.kind !== 'approval'), {
        kind: 'approval', kindKey: 'oa.kind.approval', id: 'rule', labels: { en: 'Rule', ar: 'قاعدة', cut: false },
        details: { entity: 'sales_order', steps: [{ order: 1, approverRole: 'owner', mode: 'any_one', timeoutHours: 48, escalateToRole }] },
        untrustedText: true,
      }],
    } : s)),
  });
  it.each(BOTH)('is said only when somebody else is asked then, in %s', (l) => {
    const words = messages[l].ownerApproval.detail.escalateToRole;
    const page = (to: string) => html(<OwnerApprovalView view={view(to)} port={fakePort()} />, l).textContent!;
    expect(page('accountant')).toContain(words);
    expect(page('owner')).not.toContain(words);
    expect(page('owner')).toContain(messages[l].ownerApproval.detail.timeoutHours);
  });
});

describe('W12, W20 and W21: words', () => {
  const texts = (v: unknown): string[] => (typeof v === 'string' ? [v] : v && typeof v === 'object' ? Object.values(v).flatMap(texts) : []);
  it('the salary files and the logo say what is there, not what comes later', () => {
    for (const s of [...texts(messages.en.payroll.exports), messages.en.branding.logo.hint, messages.en.demoControls.intro]) if (!s.includes('{')) expect(s).not.toMatch(/\byet\b|still being/);
    for (const s of [...texts(messages.ar.payroll.exports), messages.ar.branding.logo.hint, messages.ar.demoControls.intro]) if (!s.includes('{')) expect(s).not.toMatch(/بعد\.|حاليًا|قيد التأكيد/);
    for (const l of BOTH) for (const k of ['qatarWps', 'egyptForms', 'saudiMudad', 'uaeWps'] as const) expect(messages[l].payroll.exports[k].layout).toMatch(l === 'en' ? /layout is not confirmed/ : /غير مؤكد/);
  });
  it.each(BOTH)('every page of the practice company asks for the approval in the same words, and names an open question in the chat, in %s', (l) => {
    const m = messages[l];
    expect(new Set([m.practice.notApproved.text, m.records.plan.notApproved.text, m.practiceHome.notApproved, m.practiceAsk.notApproved, m.practiceReminders.notApproved]).size).toBe(1);
    expect(new Set([m.practice.notApproved.link, m.records.plan.notApproved.link, m.practiceHome.toApproval, m.practiceAsk.toApproval, m.practiceReminders.toApproval]).size).toBe(1);
    expect(m.practice.notApproved.text).toContain(l === 'en' ? 'open question in the chat' : 'السؤال المفتوح في المحادثة');
  });
  it.each(BOTH)('the menu tells the sales pipeline from the sales department, in %s', (l) => {
    expect(messages[l].shell.nav.crm).toBe(messages[l].crm.pipeline.title);
  });
});

describe('W22: a phone number in a form', () => {
  it.each(BOTH)('stands where the other numbers of the company stand, and reads left to right, in %s', (l) => {
    const customer = records.rows.customer![0]!;
    const fields = [{ id: 'mobile', type: 'phone', labels: { en: 'Mobile', ar: 'الجوال' } }, { id: 'credit', type: 'decimal', labels: { en: 'Credit', ar: 'الائتمان' } }] as unknown as (typeof records.entities)[number]['fields'];
    const data = { ...records, entities: records.entities.map((e) => (e.id === 'customer' ? { ...e, fields: [...e.fields, ...fields] } : e)), rows: { ...records.rows, customer: [{ ...customer, mobile: '+971 000 000 0011', credit: '5' }] } };
    const box = html(<RecordForm data={data} entityId="customer" recordId={customer.id} caller={{ roleIds: ['owner'] }} />, l);
    const [phone, credit] = [box.querySelector('input[name="mobile"]')!, box.querySelector('input[name="credit"]')!];
    expect(credit.className).toContain('numeric');
    expect(phone.className).not.toContain('numeric');
    expect(phone.getAttribute('dir')).toBe('ltr');
    expect(phone.getAttribute('type')).toBe('tel');
  });
});

describe('W23: two marks beside each other', () => {
  it('stand apart in the list of campaigns', () => {
    const css = readFileSync(join(process.cwd(), 'app/src/components/marketing/Marketing.module.css'), 'utf8');
    expect(css).toMatch(/\n\.marks\s*\{[^}]*display:\s*flex;[^}]*gap:\s*var\(--space-1\)/);
    // The class of this very file: the page takes most of its look from another one, where the name means nothing.
    const both = html(<SessionProvider><CampaignList allowed rows={campaigns} /></SessionProvider>, 'en').querySelectorAll(`.${marketingCss.marks}`);
    expect([...both].map((x) => x.children.length)).toContain(2);
  });
});

describe('W26: the arrow of a select', () => {
  // The shared look of a control may stand after these files in the built page, so each rule that changes it names its element.
  it.each([
    ['Select', 'select', 'select', 'padding-inline-end'],
    ['TextField', 'input', 'numeric', 'font-family'],
    ['DatePicker', 'input', 'input', 'font-family'],
  ])('lies beside the text, in whatever order the page loads its styles: %s', (file, element, name, rule) => {
    const css = readFileSync(join(process.cwd(), `app/src/ui/${file}.module.css`), 'utf8');
    expect(css).toMatch(new RegExp(`(^|\\n)${element}\\.${name} \\{[^}]*${rule}`));
    expect(css).not.toMatch(new RegExp(`(^|\\n)\\.${name} \\{`));
  });
});

describe('the second reading by the partner side', () => {
  it.each(BOTH)('L1: a busy answer to a deletion says what this press did, and nothing about earlier ones, in %s', (l) => {
    const { busy, busyAfterLost } = messages[l].demo.restart;
    expect(busy).toContain(l === 'en' ? 'this press did nothing' : 'فلم تفعل هذه الضغطة شيئًا');
    expect(busy).not.toMatch(/Nothing was deleted|لم يُحذف أي شيء/);
    expect(busyAfterLost).not.toBe(busy);
  });
  it.each(BOTH)('L2: a decision that could not be confirmed is not called refused, in %s', (l) => {
    expect(messages[l].ownerApproval.error['OA-015']).not.toMatch(/nothing was approved|did not go through|لم يُعتمد|لم يُنفَّذ/);
  });
  it.each(BOTH)('L3: both codes have words of their own when the service sends none, in %s', (l) => {
    const { error } = messages[l].ownerApproval;
    for (const code of ['plan_not_ready', 'no_effect'] as const) {
      expect(error[code]).toBeTruthy();
      expect(error[code]).not.toBe(error.generic);
    }
    expect(error.plan_not_ready).toMatch(l === 'en' ? /^Nothing was approved/ : /^لم يُعتمد شيء/);
  });
});

describe('W13: two ways of numbering', () => {
  const numbering = (l: Locale) => html(<BlueprintDocument view={buildBlueprintView(fixtureBlueprint, { roleIds: ['owner'] }, l)} locale={l} />, l).querySelector('#bp-numbering')!.closest('section')!.textContent!;
  it.each(BOTH)('the plan says that the practice company counts differently, only where there is one (%s)', (l) => {
    const said = messages[l].blueprint.numbering.practice;
    expect(numbering(l)).not.toContain(said);
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1');
    expect(numbering(l)).toContain(said);
    // The two samples are numbers a judge finds in the practice company.
    for (const number of said.match(/[A-Z]+-\d+/g)!) expect(JSON.stringify(askFixture)).toContain(number);
  });
});

describe('W14: where the currency stands', () => {
  const sales = { amount: '9604.68', currency: 'AED' };
  it('before the figure in English, after it in Arabic, in the line about sales that wait', () => {
    expect(html(<WaitingCall count={2} sales={sales} />).textContent).toContain('AED 9,604.68');
    expect(html(<WaitingCall count={2} sales={sales} />, 'ar').textContent).toContain('9,604.68 AED');
  });
  it.each(BOTH)('one group from left to right in a record, so an Arabic reader meets the figure first (%s)', (l) => {
    const money = html(<MoneyText money={{ value: '1150.00', currency: 'SAR' }} />, l).firstElementChild!;
    expect(money.getAttribute('dir')).toBe('ltr');
    expect(money.textContent).toBe('SAR 1,150.00');
  });
});

describe('W15: a day in the records', () => {
  it.each(BOTH)('reads as on the other pages, on a record and in a cell (%s)', (l) => {
    const record = html(<RecordForm data={records} entityId="sales_order" caller={{ roleIds: ['accountant'] }} recordId="SO-00001" />, l);
    expect(html(<DayText value="2026-10-06" />, l).querySelector('time[datetime="2026-10-06"]')!.textContent).toBe(dayText('2026-10-06', l));
    expect([...record.querySelectorAll('time')].map((x) => x.textContent)).toContain(dayText('2026-03-01', l));
  });
  it.each(['2026-02-30', '2026-13-01', '2026-10-06T09:02:00Z', 'soon', ''])('that is not a plain day stays as it is stored: %s', (value) => {
    const cell = html(<DayText value={value} />);
    expect(cell.textContent).toBe(value);
    expect(cell.querySelector('time')).toBeNull();
  });
});

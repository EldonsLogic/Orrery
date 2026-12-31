// @vitest-environment jsdom
// WEB-029: what the run record shows on a phone, and where the decision stands.
import type { ReactElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import { afterEach, describe, expect, it } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import ar from '../../../messages/ar.json';
import en from '../../../messages/en.json';
import { figureText } from '../../reports/format';
import { accessFor } from './access';
import { payrollRoles, runs, type Run } from './fixture';
import { RunRecord } from './PayrollViews';

const page = (locale: 'ar' | 'en', el: ReactElement) =>
  new DOMParser().parseFromString(
    renderToStaticMarkup(
      <NextIntlClientProvider locale={locale} messages={{ payroll: locale === 'ar' ? ar.payroll : en.payroll }} timeZone="UTC" onError={(e) => { throw e; }}>
        {el}
      </NextIntlClientProvider>,
    ),
    'text/html',
  );
const run = runs.find((r) => r.id === 'qa-2026-12')!;
type Line = (typeof run.lines)[number];

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let root: Root | null = null;
afterEach(() => { act(() => root?.unmount()); document.body.innerHTML = ''; root = null; });

/** The run with these lines, stating the headcount and totals that go with them. */
function stating(lines: Line[]): Run {
  const sum = (pick: (p: NonNullable<Line['pay']>) => string) =>
    (lines.reduce((all, l) => all + (l.pay ? Math.round(Number(pick(l.pay)) * 100) : 0), 0) / 100).toFixed(2);
  return { ...run, lines, headcount: lines.length, totals: { gross: sum((p) => p.gross), deductions: sum((p) => p.totalDeductions), net: sum((p) => p.net) } };
}

/** The record of a run with these lines, mounted, as its owner sees it. */
async function mounted(locale: 'ar' | 'en', lines: Line[], stated: Partial<Run> = {}) {
  const host = document.body.appendChild(document.createElement('div'));
  root = createRoot(host);
  await act(async () => root!.render(
    <NextIntlClientProvider locale={locale} messages={{ payroll: locale === 'ar' ? ar.payroll : en.payroll }} timeZone="UTC" onError={(e) => { throw e; }}>
      <RunRecord access={accessFor(() => true, ['owner'])} id={run.id} rows={[{ ...stating(lines), ...stated }]} />
    </NextIntlClientProvider>,
  ));
  const t = (locale === 'ar' ? ar : en).payroll.approval;
  const button = (label: string) => [...host.querySelectorAll('button')].find((b) => b.textContent === label)!;
  const card = () => [...host.querySelectorAll('h2')].find((h) => h.textContent === t.title)!.parentElement!;
  return { host, t, card, approve: () => act(async () => button(t.approve).click()), confirm: () => button(t.confirmApprove) };
}
const paid = (n: number): Line[] => Array.from({ length: n }, (_, i) => ({ ...run.lines[0]!, employeeId: `p${i}` }));

const SENTENCES = {
  en: {
    1: ['This run has 1 person. Their pay is listed below.', 'run with 1 person?'],
    2: ['This run has 2 people. Their pay is listed below.', 'run with 2 people?'],
    11: ['This run has 11 people. Their pay is listed below.', 'run with 11 people?'],
    100: ['This run has 100 people. Their pay is listed below.', 'run with 100 people?'],
  },
  ar: {
    1: ['في هذا المسير موظف واحد. أجره مدرج أدناه.', '(موظف واحد)'],
    2: ['في هذا المسير موظفان. أجراهما مدرجان أدناه.', '(موظفان)'],
    11: ['في هذا المسير 11 موظفًا. أجورهم مدرجة أدناه.', '(11 موظفًا)'],
    100: ['في هذا المسير 100 موظف. أجورهم مدرجة أدناه.', '(100 موظف)'],
  },
} as const;

describe.each(['en', 'ar'] as const)('before a run is approved (%s)', (locale) => {
  it.each([1, 2, 11, 100] as const)('says that the run has %i people, links to them, and asks again with the number', async (n) => {
    const page = await mounted(locale, paid(n));
    const [sentence, asked] = SENTENCES[locale][n];
    const said = () => [...page.card().querySelectorAll('p')].map((p) => p.textContent);
    expect(said()).toContain(sentence);
    const link = page.card().querySelector('a')!;
    expect(page.host.querySelector(link.getAttribute('href')!)!.querySelector('table')).not.toBeNull();
    // Nobody in this run is without pay.
    expect(page.card().querySelector('ul')).toBeNull();
    await page.approve();
    expect(said().join(' ')).toContain(asked);
    expect(said()).toContain(sentence);
  });

  it.each([
    ['missing', undefined],
    ['zero', { ...run.lines[0]!.pay!, net: '0.00' }],
    ['below zero', { ...run.lines[0]!.pay!, net: '-1250.50' }],
  ])('names a person whose pay is %s, before and in the question', async (_, pay) => {
    const page = await mounted(locale, [run.lines[0]!, { employeeId: 'e2', pay }]);
    const name = locale === 'ar' ? 'يوسف ناصر' : 'Yousef Nasser';
    const start = locale === 'ar' ? 'واحد منهم' : '1 of them has';
    const check = () => {
      expect(page.card().textContent).toContain(start);
      expect([...page.card().querySelectorAll('li')].map((li) => li.textContent)).toEqual([name]);
    };
    check();
    await page.approve();
    expect(page.confirm()).toBeDefined();
    check();
  });

  it('counts two people without pay as two', async () => {
    const page = await mounted(locale, [run.lines[0]!, { employeeId: 'e2' }, { employeeId: 'e3' }]);
    expect(page.card().textContent).toContain(locale === 'ar' ? 'اثنان منهم' : '2 of them have');
    expect(page.card().querySelectorAll('li')).toHaveLength(2);
  });

  it('counts everyone in the run, not the paid ones only, with the question directly above its buttons', async () => {
    const page = await mounted(locale, [run.lines[0]!, { employeeId: 'e2' }, run.lines[2]!]);
    const [sentence, asked] = locale === 'ar'
      ? ['في هذا المسير 3 موظفين. أجورهم مدرجة أدناه.', '(3 موظفين)']
      : ['This run has 3 people. Their pay is listed below.', 'run with 3 people?'];
    const said = () => [...page.card().querySelectorAll('p')];
    expect(said().map((p) => p.textContent)).toContain(sentence);
    await page.approve();
    const question = said().find((p) => p.textContent!.includes(asked))!;
    expect(question.nextElementSibling!.contains(page.confirm()!)).toBe(true);
  });

  it('says on a phone that pay is missing, and offers no payslip there or in the table', async () => {
    const page = await mounted(locale, [{ employeeId: 'e2' }]);
    const under = page.host.querySelector('th [class*="phoneOnly"]')!;
    expect(under.querySelector('p')!.textContent).toBe((locale === 'ar' ? ar : en).payroll.runs.noPay);
    expect(under.querySelector('dl')).toBeNull();
    expect(page.host.querySelectorAll('a[href*="payslips"]')).toHaveLength(0);
  });
});

describe.each(['en', 'ar'] as const)('payroll run record (%s)', (locale) => {
  const t = (locale === 'ar' ? ar : en).payroll;
  const figure = (v: string) => figureText(v, locale, 'latn');

  it('puts the decision after the totals and the warnings, before the people', () => {
    const doc = page(locale, <RunRecord access={accessFor(() => true, ['owner'])} id={run.id} />);
    const at = (title: string) => [...doc.querySelectorAll('h2')].find((h) => h.textContent === title)!;
    const inOrder = [doc.querySelector('dl')!, at(t.issues.title), at(t.approval.title), doc.querySelector('table')!];
    inOrder.slice(1).forEach((next, i) => expect(inOrder[i]!.compareDocumentPosition(next) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy());
  });

  it("gives every person's amounts and payslip under the name, as the columns give them", () => {
    const rows = [...page(locale, <RunRecord access={accessFor(() => true, ['owner'])} id={run.id} />).querySelectorAll('tbody tr')];
    expect(rows).toHaveLength(run.lines.length);
    run.lines.forEach((line, i) => {
      const under = rows[i]!.querySelector('th [class*="phoneOnly"]')!;
      const pairs = [...under.querySelectorAll('dl > div')].map((d) => [d.querySelector('dt')!.textContent, d.querySelector('dd')!.textContent]);
      expect(pairs).toEqual([
        [t.fields.gross, figure(line.pay!.gross)],
        [t.fields.deductions, figure(line.pay!.totalDeductions)],
        [t.fields.net, figure(line.pay!.net)],
      ]);
      const wide = [...rows[i]!.querySelectorAll('td[class*="wide"]')];
      expect(wide.map((c) => c.textContent).slice(0, 3)).toEqual(pairs.map((p) => p[1]));
      expect(under.querySelector('a')!.outerHTML).toBe(wide[3]!.querySelector('a')!.outerHTML);
    });
  });

  it('puts no amount and no payslip under a name for a role without salary access', () => {
    const doc = page(locale, <RunRecord access={accessFor((a) => a === '/payroll/', ['accountant'])} id={run.id} />);
    expect(doc.querySelectorAll('[class*="phoneOnly"], a[href*="payslips"]')).toHaveLength(0);
    expect(doc.body.textContent).not.toContain(figure(run.lines[0]!.pay!.net));
  });
});

describe.each(['en', 'ar'] as const)('a run that does not match itself (%s)', (locale) => {
  const t = (locale === 'ar' ? ar : en).payroll;
  const fill = (text: string, values: Record<string, string>) => text.replace(/\{(\w+)\}/g, (_, k: string) => values[k]!);
  const [first, second] = [run.lines[0]!, run.lines[1]!];

  async function refused(page: Awaited<ReturnType<typeof mounted>>, sentences: string[]) {
    for (const sentence of sentences) expect(page.host.textContent).toContain(sentence);
    const approve = [...page.host.querySelectorAll('button')].find((b) => b.textContent === t.approval.approve)!;
    expect(approve.disabled).toBe(true);
    await page.approve();
    expect(page.confirm()).toBeUndefined();
    expect(page.host.textContent).toContain(t.approval.blocked);
  }

  it('cannot be approved with nobody in the list', async () => {
    await refused(await mounted(locale, [], { headcount: 3, totals: run.totals }), [t.issues.noPeople]);
  });

  it('cannot be approved with fewer people than it states', async () => {
    const page = await mounted(locale, [first, second], { headcount: 5 });
    await refused(page, [fill(t.issues.headcount, { stated: '5', listed: '2' })]);
  });

  it('cannot be approved with totals that do not add up, to the last cent', async () => {
    const page = await mounted(locale, [first, second], { totals: { ...stating([first, second]).totals!, net: '28300.01' } });
    await refused(page, [fill(t.issues.totals, { field: t.fields.net, total: '28,300.01' })]);
    expect(page.host.textContent).not.toContain(fill(t.issues.totals, { field: t.fields.gross, total: '29,300.00' }));
  });

  it('compares amounts as exact decimals, however large', async () => {
    const huge = { ...first, pay: { ...first.pay!, gross: '90071992547409.93', totalDeductions: '0.00', net: '90071992547409.93' } };
    const small = { ...second, pay: { ...second.pay!, gross: '0.10', totalDeductions: '0.00', net: '0.20' } };
    const totals = { gross: '90071992547410.03', deductions: '0.00', net: '90071992547410.13' };
    const page = await mounted(locale, [huge, small], { totals });
    await page.approve();
    expect(page.confirm()).toBeDefined();
    act(() => root!.unmount());
    document.body.innerHTML = '';
    await refused(await mounted(locale, [huge, small], { totals: { ...totals, net: '90071992547410.12' } }), []);
  });

  it('names a person without an employee record, and shows five names before the rest', async () => {
    const gone = Array.from({ length: 7 }, (_, i) => ({ employeeId: `gone-${i}` }));
    const page = await mounted(locale, [first, ...gone]);
    const items = () => [...page.card().querySelectorAll('li')].map((li) => li.textContent);
    expect(items()).toEqual([0, 1, 2, 3, 4].map((i) => fill(t.approval.unknown, { id: `gone-${i}` })));
    const more = [...page.card().querySelectorAll('a')].find((a) => a.textContent === fill(t.approval.more, { n: '2' }))!;
    expect(more.getAttribute('href')).toBe('#payroll-people');
    const warning = () => page.card().querySelector('ul')!.closest('[role]')!.getAttribute('role');
    expect(warning()).toBe('alert');
    await page.approve();
    // Polite beside the question, which has the focus.
    expect(warning()).toBe('status');
    expect(items()).toHaveLength(5);
  });

  it('writes every count with a placeholder that takes Latin digits', () => {
    for (const text of [t.approval.confirm, t.approval.people, t.approval.noPay]) expect(text).not.toContain('#');
  });
});

describe('who may approve', () => {
  it('never lets a role without salary access approve, even one listed as an approver', () => {
    payrollRoles.approve.push('accountant');
    try {
      expect(accessFor((a) => a === '/payroll/', ['accountant'])).toEqual({ view: true, salaries: false, approve: false });
    } finally {
      payrollRoles.approve.pop();
    }
  });
});

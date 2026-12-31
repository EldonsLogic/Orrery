import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import type { ReactElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import { describe, expect, it } from 'vitest';
import ar from '../../../messages/ar.json';
import en from '../../../messages/en.json';
import { accessFor, exportRun, runFor } from './access';
import { employees, runs } from './fixture';
import { EgyptForms, ExportIndex, QatarWps, SaudiMudad, UaeWps } from './ExportViews';
import { Payslip } from './Payslip';
import { RunList, RunRecord } from './PayrollViews';
import { readPlan } from '../../access/plan';
import { samplePlan } from '../../access/sample';
import { SideNav } from '../shell/SideNav';
import { fixtureSession } from '../../lib/session';

const render = (locale: 'ar' | 'en', el: ReactElement) =>
  renderToStaticMarkup(
    <NextIntlClientProvider locale={locale} messages={{ payroll: locale === 'ar' ? ar.payroll : en.payroll }} timeZone="UTC" onError={(e) => { throw e; }}>
      {el}
    </NextIntlClientProvider>,
  );
const entries = (o: unknown, p = ''): Array<[string, string]> =>
  Object.entries(o as Record<string, unknown>).flatMap(([k, v]) =>
    typeof v === 'object' && v !== null ? entries(v, `${p}${k}.`) : [[`${p}${k}`, String(v)] as [string, string]],
  );

const owner = accessFor(() => true, ['owner']);
const officer = accessFor(() => true, ['payroll_officer']);
const accountant = accessFor((a) => a === '/payroll/', ['accountant']);
const nobody = accessFor(() => false, ['sales_rep']);
/** Every stored amount, as it would be printed. */
const figures = [...new Set(runs.flatMap((r) => r.lines.flatMap((l) => [l.pay!.net, l.pay!.gross])).concat(runs.flatMap((r) => [r.totals!.net, r.totals!.gross])))].map((v) =>
  new Intl.NumberFormat('en', { minimumFractionDigits: 2 }).format(Number(v)),
);
const noFigures = (out: string) => {
  for (const f of figures) expect(out).not.toContain(f);
};

describe('payroll access', () => {
  it('denies by default and separates seeing runs, seeing salaries and approving', () => {
    expect(nobody).toEqual({ view: false, salaries: false, approve: false });
    expect(accessFor(() => false, [])).toEqual(nobody);
    expect(accountant).toEqual({ view: true, salaries: false, approve: false });
    expect(officer).toEqual({ view: true, salaries: true, approve: false });
    expect(owner).toEqual({ view: true, salaries: true, approve: true });
    expect(accessFor((a) => a === '/payroll/exports/', ['owner'])).toEqual(nobody);
  });
  it('removes every amount from the data of a caller without salary access', () => {
    for (const r of runs) expect(JSON.stringify(runFor(r, accountant))).not.toMatch(/\d+\.\d{2}|"pay"|"totals"/);
  });
  it('exports only from an approved run', () => {
    expect(exportRun(runs, 'qa')?.id).toBe('qa-2026-11');
    expect(exportRun(runs, 'eg')?.id).toBe('eg-2026-11');
    expect(exportRun(runs.filter((r) => r.status !== 'approved'), 'qa')).toBeUndefined();
  });
});

describe('payroll fixture is coherent', () => {
  const cents = (v: string) => Math.round(Number(v) * 100);
  const sum = (list: string[]) => list.reduce((a, v) => a + cents(v), 0);
  it('has lines that agree with their components and runs that agree with their lines', () => {
    for (const r of runs) {
      for (const { pay, employeeId } of r.lines) {
        expect(employees.map((e) => e.id)).toContain(employeeId);
        expect(sum(pay!.earnings.map((x) => x.amount))).toBe(cents(pay!.gross));
        expect(sum(pay!.deductions.map((x) => x.amount))).toBe(cents(pay!.totalDeductions));
        expect(cents(pay!.gross) - cents(pay!.totalDeductions)).toBe(cents(pay!.net));
      }
      expect(r.headcount).toBe(r.lines.length);
      expect(sum(r.lines.map((l) => l.pay!.gross))).toBe(cents(r.totals!.gross));
      expect(sum(r.lines.map((l) => l.pay!.totalDeductions))).toBe(cents(r.totals!.deductions));
      expect(sum(r.lines.map((l) => l.pay!.net))).toBe(cents(r.totals!.net));
    }
  });
  it('holds only masked identifiers', () => {
    for (const e of employees) for (const v of [e.nationalIdMasked, e.bankAccountMasked, e.insuranceNumberMasked]) if (v) expect(v).toMatch(/^•+\d{2,4}$/);
  });
});

describe.each(['en', 'ar'] as const)('payroll screens (%s)', (locale) => {
  const t = (locale === 'ar' ? ar : en).payroll;
  const name = (id: string) => employees.find((e) => e.id === id)!.name[locale];
  const all = (access: typeof owner) => [
    <RunList key="1" access={access} rows={runs} />,
    <RunRecord key="2" access={access} id="qa-2026-12" />,
    <Payslip key="3" access={access} runId="qa-2026-12" employeeId="e1" />,
    <ExportIndex key="4" access={access} />,
    <QatarWps key="5" access={access} rows={runs} />,
    <EgyptForms key="6" access={access} rows={runs} />,
    <SaudiMudad key="7" access={access} rows={runs} />,
    <UaeWps key="8" access={access} rows={runs} />,
  ];

  it('lists runs with status, totals and a link to each', () => {
    const out = render(locale, <RunList access={owner} rows={runs} />);
    for (const r of runs) expect(out).toMatch(new RegExp(`href="/payroll/runs/${r.id}/?"`));
    expect(out).toContain('37,200.00');
    expect(out).toContain(t.status.awaiting_approval);
  });
  it('gives only the approver the decision', () => {
    const run = (access: typeof owner) => render(locale, <RunRecord access={access} id="qa-2026-12" />);
    expect(run(owner)).toContain(t.approval.approve);
    expect(run(officer)).not.toContain('<button');
    expect(run(officer)).toContain(t.approval.ownerOnly);
  });
  it('offers no decision on a draft or an approved run', () => {
    for (const id of ['eg-2026-12', 'qa-2026-11']) expect(render(locale, <RunRecord access={owner} id={id} />)).not.toContain('<button');
    expect(render(locale, <RunRecord access={owner} id="eg-2026-12" />)).toContain(t.issues.blocking);
  });
  it('blocks approval while a must-fix item is open, and offers no decision on a returned run', () => {
    const waiting = runs.find((r) => r.id === 'qa-2026-12')!;
    const stuck = [{ ...waiting, issues: [{ key: 'missingBankAccount' as const, employeeId: 'e1', blocking: true }] }];
    const out = render(locale, <RunRecord access={owner} id="qa-2026-12" rows={stuck} />);
    expect(out).toMatch(new RegExp(`<button[^>]*disabled=""[^>]*>${t.approval.approve}<`));
    expect(out).toContain(t.approval.blocked.replaceAll('"', '&quot;'));
    const back = render(locale, <RunRecord access={owner} id="qa-2026-12" rows={[{ ...waiting, status: 'returned' }]} />);
    expect(back).not.toContain('<button');
    expect(back).toContain(t.approval.returned);
  });
  it('gives a role without salary access no per-person issue and no export tab', () => {
    const out = render(locale, <RunRecord access={accountant} id="qa-2026-12" />);
    expect(out).not.toContain(t.issues.unpaidLeave);
    expect(out).not.toMatch(/href="\/payroll\/exports/);
  });
  it('hides every salary figure from a role without salary access', () => {
    for (const el of all(accountant)) noFigures(render(locale, el));
    const out = render(locale, <RunRecord access={accountant} id="qa-2026-12" />);
    expect(out).toContain(t.salariesHidden);
    expect(out).toContain(name('e1'));
    expect(out).not.toMatch(/\/payslips\//);
  });
  it('shows nothing about people to a role without payroll access', () => {
    for (const el of all(nobody)) {
      const out = render(locale, el);
      expect(out).toContain(t.denied);
      expect(out).toMatch(/<h1[ >]/);
      expect(out).not.toContain(name('e1'));
      noFigures(out);
    }
  });
  it.each(['ar', 'en'] as const)('shows a payslip in %s whatever the interface language', (doc) => {
    const out = render(locale, <Payslip access={owner} runId="qa-2026-12" employeeId="e2" initialLanguage={doc} />);
    const d = (doc === 'ar' ? ar : en).payroll;
    expect(out).toContain(`lang="${doc}" dir="${doc === 'ar' ? 'rtl' : 'ltr'}"`);
    expect(out).toContain(d.components.loan);
    expect(out).toContain(d.payslip.notFinal);
    expect(out).toContain(employees.find((e) => e.id === 'e2')!.name[doc]);
    expect(out).toContain('9,300.00');
  });
  it('previews the Qatar file from the approved run, with no download', () => {
    const out = render(locale, <QatarWps access={owner} rows={runs} />);
    expect(out).toContain('PAY-QA-2026-11');
    expect(out).toContain('9,300.00');
    expect(out).toContain('••••3107');
    expect(out).toMatch(/<button[^>]*disabled/);
    expect(out).not.toMatch(/\sdownload=/);
  });
  it('previews both Egypt filings', () => {
    const out = render(locale, <EgyptForms access={owner} rows={runs} />);
    expect(out).toContain('PAY-EG-2026-11');
    expect(out).toContain(t.exports.egyptForms.insurance);
    expect(out).toContain(t.exports.egyptForms.tax);
    expect(out.match(/<button[^>]*disabled/g)).toHaveLength(2);
  });
  it('links all four exports and marks none as coming later', () => {
    const out = render(locale, <ExportIndex access={owner} />);
    for (const id of ['qatar-wps', 'egypt-forms', 'saudi-mudad', 'uae-wps']) expect(out).toMatch(new RegExp(`href="/payroll/exports/${id}/?"`));
    expect(t.exports).not.toHaveProperty('later');
  });
  it.each([
    ['saudiMudad', SaudiMudad, 'sa', 'SAR'],
    ['uaeWps', UaeWps, 'ae', 'AED'],
  ] as const)('previews %s from the approved run: who and net pay only, layout not confirmed, no download', (id, View, market, currency) => {
    const run = exportRun(runs, market)!;
    expect(run.currency).toBe(currency);
    const out = render(locale, <View access={owner} rows={runs} />);
    expect(out).toContain(run.code);
    expect(out).toContain(t.exports[id].layout);
    expect(out).toContain(t.exports[id].download);
    for (const l of run.lines) expect(out).toContain(name(l.employeeId));
    expect(out.match(/<th scope="col"/g)).toHaveLength(2);
    expect(out).not.toContain('••');
    expect(out).toMatch(/<button[^>]*disabled/);
    expect(out).not.toMatch(/\sdownload=/);
    expect(render(locale, <View access={owner} rows={[]} />)).toContain(t.exports.noRun);
    expect(render(locale, <View access={accountant} rows={runs} />)).toContain(t.deniedSalaries);
  });
  it('says that the Qatar file layout is not confirmed', () => {
    expect(t.exports.qatarWps.layout).toContain(locale === 'ar' ? 'غير مؤكد' : 'not confirmed');
  });
  it('marks the run page as sample data before any decision', () => {
    for (const access of [owner, accountant]) expect(render(locale, <RunRecord access={access} id="qa-2026-12" />)).toContain(t.sampleNotice);
  });
  it.each(['ar', 'en'] as const)('puts the currency code by the language, on a total and on a %s payslip', (doc) => {
    const ordered = (out: string, lang: 'ar' | 'en', figure: string) => {
      const code = '<bdi dir="ltr" class="[^"]*">QAR</bdi>';
      const number = `<bdi dir="ltr" class="[^"]*">${figure}</bdi>`;
      expect(out).toMatch(new RegExp(lang === 'en' ? `${code} ${number}` : `${number} ${code}`));
    };
    ordered(render(locale, <RunList access={owner} rows={runs} />), locale, '37,200.00');
    ordered(render(locale, <Payslip access={owner} runId="qa-2026-12" employeeId="e2" initialLanguage={doc} />), doc, '9,300.00');
  });
  it('names the payslip document by its own heading', () => {
    const out = render(locale, <Payslip access={owner} runId="qa-2026-12" employeeId="e2" />);
    const id = out.match(/<article[^>]*aria-labelledby="([^"]+)"/)?.[1];
    expect(id).toBeTruthy();
    expect(out).toContain(`<h2 id="${id}"`);
    expect(out.slice(out.indexOf(`<h2 id="${id}"`)).split('</h2>')[0]).toContain(t.payslip.documentTitle.split(' {')[0]);
  });
  const exportPages = [
    ['qatarWps', QatarWps, 1],
    ['egyptForms', EgyptForms, 2],
    ['saudiMudad', SaudiMudad, 1],
    ['uaeWps', UaeWps, 1],
  ] as const;
  it.each(exportPages)('%s marks itself as sample data under the title and says why there is no file', (_, View, downloads) => {
    const out = render(locale, <View access={owner} rows={runs} />);
    expect(out.indexOf(t.sampleNotice)).toBeGreaterThan(out.indexOf('</h1>'));
    expect(out.indexOf(t.sampleNotice)).toBeLessThan(out.indexOf('<table'));
    expect(out.split(t.exports.notConnected)).toHaveLength(downloads + 1);
    expect(t.exports.notConnected).not.toContain(locale === 'ar' ? 'التجريبية' : 'sample data');
  });
  it('shows the layout notice on the Qatar and Egypt pages', () => {
    expect(render(locale, <QatarWps access={owner} rows={runs} />)).toContain(t.exports.qatarWps.layout);
    expect(render(locale, <EgyptForms access={owner} rows={runs} />)).toContain(t.exports.egyptForms.layout);
  });
  it.each(exportPages)('%s says a run without people has none, not that there are no runs', (_, View) => {
    const none = runs.map((r) => ({ ...r, lines: [] }));
    const out = render(locale, <View access={owner} rows={none} />);
    expect(out).toContain(t.runs.noPeople);
    expect(out).not.toContain(t.runs.empty);
  });
  it('says the same on the run page', () => {
    const out = render(locale, <RunRecord access={owner} id="qa-2026-12" rows={runs.map((r) => ({ ...r, lines: [] }))} />);
    expect(out).toContain(t.runs.noPeople);
    expect(out).not.toContain(t.runs.empty);
  });
  it('sets every empty sentence on a line of its own with space around it', () => {
    const none = runs.map((r) => ({ ...r, lines: [] }));
    const line = (sentence: string) => new RegExp(`<p class="[^"]*emptyLine[^"]*">${sentence.replaceAll('.', '\\.')}</p>`);
    expect(render(locale, <RunList access={owner} rows={[]} />)).toMatch(line(t.runs.empty));
    for (const el of [<RunRecord key="r" access={owner} id="qa-2026-12" rows={none} />, ...[QatarWps, EgyptForms, SaudiMudad, UaeWps].map((View, i) => <View key={i} access={owner} rows={none} />)]) {
      const out = render(locale, el);
      expect(out).toMatch(line(t.runs.noPeople));
      expect(out.split(t.runs.noPeople).length).toBe(out.split('emptyLine').length);
    }
    expect(readFileSync(join(__dirname, 'Payroll.module.css'), 'utf8')).toMatch(/\.emptyLine \{[^}]*padding: var\(--space-/);
  });
  it('puts the status right after the month in the run list', () => {
    const out = render(locale, <RunList access={owner} rows={runs} />);
    const heads = [...out.matchAll(/<th scope="col"[^>]*>(.*?)<\/th>/g)].map((m) => m[1]!.replace(/<[^>]*>/g, ''));
    expect(heads.slice(0, 2)).toEqual([t.fields.period, t.fields.status]);
  });
  it('draws the sample Saudi IDs at ten characters', () => {
    for (const e of employees.filter((x) => x.code.startsWith('SA-'))) expect(e.nationalIdMasked).toMatch(/^•{6}\d{4}$/);
  });
  it('asks for an approved run before any export', () => {
    expect(render(locale, <QatarWps access={owner} rows={[]} />)).toContain(t.exports.noRun);
    expect(render(locale, <EgyptForms access={owner} rows={[]} />)).toContain(t.exports.noRun);
  });
  it('keeps a heading when a record is not found', () => {
    for (const el of [<RunRecord key="r" access={owner} id="nope" />, <Payslip key="p" access={owner} runId="qa-2026-12" employeeId="nope" />]) {
      expect(render(locale, el)).toContain(t.notFound);
    }
  });
});

describe.each(['en', 'ar'] as const)('payroll sidebar link and title (%s)', (locale) => {
  const all = locale === 'ar' ? ar : en;
  const nav = (roles: string[]) => {
    if (fixtureSession.status !== 'ready') throw new Error('fixture session');
    return renderToStaticMarkup(
      <NextIntlClientProvider locale={locale} messages={{ shell: all.shell, marks: all.marks }} timeZone="UTC">
        <SideNav access={{ status: 'ready', plan: readPlan(samplePlan)! }} claims={{ ...fixtureSession.claims, roles }} onNavigate={() => {}} />
      </NextIntlClientProvider>,
    );
  };
  it('links to payroll only for the payroll roles that the plan has', () => {
    for (const role of ['owner', 'accountant']) expect(nav([role])).toMatch(/href="\/payroll\/?"/);
    expect(nav(['owner'])).toContain(all.shell.nav.payroll);
    for (const role of ['sales_rep', 'payroll_officer']) expect(nav([role])).not.toMatch(/href="\/payroll/);
  });
  it('has a page title', () => {
    expect(all.pwa.pageTitle.payroll).toBeTruthy();
    expect(readFileSync(join(__dirname, '../RouteTitle.tsx'), 'utf8')).toMatch(/ROUTES = \[[^\]]*'payroll'/);
  });
});

describe('payroll i18n, tokens and names', () => {
  const files = readdirSync(__dirname).filter((f) => !f.includes('.test.'));
  const source = files.map((f) => readFileSync(join(__dirname, f), 'utf8')).join('\n');
  it('has matching keys and placeholders, and Arabic text in Arabic', () => {
    const e = new Map(entries(en.payroll));
    const a = new Map(entries(ar.payroll));
    expect([...a.keys()].sort()).toEqual([...e.keys()].sort());
    for (const [k, v] of a) {
      if (k !== 'payslip.languages.en') expect(v).toMatch(/[؀-ۿ]/);
      // By name: a plural message repeats a placeholder once per form, and Arabic has more forms than English.
      const names = (s: string) => [...new Set(s.match(/\{\w+\}/g))].sort();
      expect(names(v), k).toEqual(names(e.get(k)!));
    }
  });
  it('takes every font weight from a token', () => {
    expect(readFileSync(join(__dirname, 'Payroll.module.css'), 'utf8')).not.toMatch(/font-weight:\s*\d/);
  });
  it('uses tokens only', () => {
    for (const f of files.filter((x) => x.endsWith('.css'))) {
      expect(readFileSync(join(__dirname, f), 'utf8')).not.toMatch(/#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(/);
    }
  });
  it('shows no engine name', () => {
    for (const n of ['fra' + 'ppe', 'erp' + 'next']) expect((source + JSON.stringify([en.payroll, ar.payroll])).toLowerCase()).not.toContain(n);
  });
});

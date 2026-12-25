// @vitest-environment jsdom
// WEB-029: what the run record shows on a phone, and where the decision stands.
import type { ReactElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import { describe, expect, it } from 'vitest';
import ar from '../../../messages/ar.json';
import en from '../../../messages/en.json';
import { figureText } from '../../reports/format';
import { accessFor } from './access';
import { runs } from './fixture';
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

describe.each(['en', 'ar'] as const)('payroll run record (%s)', (locale) => {
  const t = (locale === 'ar' ? ar : en).payroll;
  const figure = (v: string) => figureText(v, locale, 'latn');

  it('puts the decision after the totals and the warnings, before the people', () => {
    const doc = page(locale, <RunRecord access={accessFor(['owner'])} id={run.id} />);
    const at = (title: string) => [...doc.querySelectorAll('h2')].find((h) => h.textContent === title)!;
    const inOrder = [doc.querySelector('dl')!, at(t.issues.title), at(t.approval.title), doc.querySelector('table')!];
    inOrder.slice(1).forEach((next, i) => expect(inOrder[i]!.compareDocumentPosition(next) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy());
  });

  it("gives every person's amounts and payslip under the name, as the columns give them", () => {
    const rows = [...page(locale, <RunRecord access={accessFor(['owner'])} id={run.id} />).querySelectorAll('tbody tr')];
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
    const doc = page(locale, <RunRecord access={accessFor(['accountant'])} id={run.id} />);
    expect(doc.querySelectorAll('[class*="phoneOnly"], a[href*="payslips"]')).toHaveLength(0);
    expect(doc.body.textContent).not.toContain(figure(run.lines[0]!.pay!.net));
  });
});

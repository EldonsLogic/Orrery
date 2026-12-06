import { describe, expect, it } from 'vitest';
import { PAGES } from '../site/pages';
import { readToolsFile, TOOL_PATHS } from '../site/tools/copy';
import { EINVOICE, EOSB, VAT, ZAKAT } from '../site/tools/rules';
import en from '../../messages/en.json';
import ar from '../../messages/ar.json';

const shape = (o: unknown, p = ''): string[] => {
  if (Array.isArray(o)) return [`${p}[${o.length}]`, ...o.flatMap((v, i) => shape(v, `${p}[${i}]`))];
  if (o && typeof o === 'object') return Object.entries(o).flatMap(([k, v]) => shape(v, `${p}.${k}`));
  return [`${p}:${typeof o}`];
};
const texts = (o: unknown): string[] =>
  Array.isArray(o) ? o.flatMap(texts) : o && typeof o === 'object' ? Object.values(o).flatMap(texts) : typeof o === 'string' ? [o] : [];
const file = readToolsFile();
const ENGINE = new RegExp(`${'frap'}pe|${'erp'}next`, 'i'); // spelled in parts so this file itself passes the hygiene scan

describe('tools and integrations copy', () => {
  it('has the same keys, list lengths and placeholders in English and Arabic', () => {
    expect(shape(file.ar)).toEqual(shape(file.en));
    for (const [a, b] of texts(file.en).map((t, i) => [t, texts(file.ar)[i]])) {
      expect(a.match(/\{\w+\}/g)?.sort() ?? [], a).toEqual(b.match(/\{\w+\}/g)?.sort() ?? []);
    }
  });
  it('has Arabic text that is Arabic, not a copy of the English', () => {
    const en = texts(file.en);
    const ar = texts(file.ar);
    ar.forEach((t, i) => {
      if (/^[\d.%\s]+$/.test(t) || /^\{n\}$/.test(t) || /^[a-zA-Z]+$/.test(t)) return; // plain numbers, and ids, icon names and status keys
      expect(t, en[i]).toMatch(/[؀-ۿ]/);
      expect(t).not.toBe(en[i]);
    });
  });
  it('never names the engine, never writes the product in Arabic script, never shows a placeholder', () => {
    for (const t of [...texts(file.en), ...texts(file.ar)]) {
      expect(t).not.toMatch(ENGINE);
      expect(t).not.toContain('سيشنا');
      expect(t).not.toMatch(/lorem|TODO|TBD/i);
    }
  });
  it('names no integration provider (no adapter is specified yet)', () => {
    const names = /salla|zid|shopify|stripe|tap payments|moyasar|hyperpay|paytabs|tabby|tamara|aramex|smsa|mailchimp|sendgrid|odoo|zoho/i;
    for (const t of texts(file.en.integrations)) expect(t).not.toMatch(names);
  });
  it('has a page and messages for every tool page', () => {
    for (const path of Object.keys(TOOL_PATHS)) {
      const p = PAGES.find((x) => x.path === path)!;
      expect(p, path).toBeDefined();
      expect(p.parent).toBe('tools');
      for (const m of [en, ar]) expect((m.pages as Record<string, { title: string; description: string }>)[p.id]?.title).toBeTruthy();
    }
  });
  it('shows the accountant sign-off notice in both languages', () => {
    expect(file.en.common.signoffBody).toMatch(/accountant/i);
    expect(file.ar.common.signoffBody).toMatch(/محاسب/);
  });
  it('keeps the displayed rule values in step with the rules in code', () => {
    const e = file.en;
    expect(e.eosb.ruleRows.values.AE1).toBe(`${EOSB.AE.firstTierDays} days`);
    expect(e.eosb.ruleRows.values.AE2).toBe(`${EOSB.AE.laterTierDays} days`);
    expect(e.eosb.ruleRows.values.AE4).toBe('2 years of wage');
    expect(EOSB.AE.capMonths).toBe(24);
    expect(e.zakat.ruleRows.rateValue).toContain(`${ZAKAT.rateBp / 100}%`);
    expect(e.zakat.ruleRows.rateValue).toContain(`${ZAKAT.gregorianDays}/${ZAKAT.hijriDays}`);
    expect(e.readiness.ruleRows.values.SA1).toContain(EINVOICE.SA.wave24.date.slice(0, 4));
    expect(e.readiness.ruleRows.values.SA2).toContain('1 February 2027');
    expect(EINVOICE.SA.wave25.date).toBe('2027-02-01');
    expect(e.readiness.ruleRows.values.AE1).toContain('30 October 2026');
    expect(EINVOICE.AE.large[0].date).toBe('2026-10-30');
    expect(EINVOICE.AE.small[1].date).toBe('2027-07-01');
    expect(VAT.SA.rateBp + VAT.AE.rateBp).toBe(2000);
  });

  describe('review fixes (PR 483 round 3)', () => {
    const e = file.en;
    const a = file.ar;
    it('zakat: equity is the start-of-year figure, financing has its own capped field, profit is not counted twice (items 1, 2)', () => {
      expect(e.zakat.equityHint).toMatch(/start of the year/i);
      expect(a.zakat.equityHint).toContain('بداية السنة');
      expect(e.zakat.financingLabel).toMatch(/only up to your deductions/i);
      expect(a.zakat.financingLabel).toContain('الحسومات');
      expect(e.zakat.notModelled.join(' ')).toMatch(/Article 28/);
      expect(e.zakat.notModelled.join(' ')).toMatch(/Article 25/);
      expect(e.zakat.notModelled.join(' ')).toMatch(/Article 17/);
      expect(a.zakat.notModelled.join(' ')).toMatch(/28/);
      expect(a.zakat.notModelled.join(' ')).toMatch(/17/);
    });
    it('zakat: the Gregorian rate is 2.58% (2.5777%), sourced, with leap years not modelled (item 3)', () => {
      for (const t of [...texts(file.en.zakat), ...texts(file.ar.zakat)]) expect(t).not.toMatch(/2\.57%/);
      expect(e.zakat.ruleRows.rateValue).toContain('2.5777%');
      expect(a.zakat.ruleRows.rateValue).toContain('2.5777%');
      expect(e.zakat.ruleRows.rateValue).not.toMatch(/UNVERIFIED/i);
      expect(e.zakat.ruleRows.rateValue).toContain('15(2)');
      expect(e.zakat.notModelled.join(' ')).toContain('366');
      expect(a.zakat.notModelled.join(' ')).toContain('366');
      expect(e.zakat.years.gregorian).toContain('2.58%');
    });
    it('zakat: the base floor is stated as general, with the Article 27(2) exception (item 4)', () => {
      expect(e.zakat.faq[1].a).toMatch(/Article 27|lower/);
      expect(a.zakat.faq[1].a).toMatch(/27/);
      for (const t of texts(file.en.zakat)) expect(t).not.toMatch(/never below|no less than adjusted/i);
      expect(e.zakat.ruleRows.layoutValue).toMatch(/generally/i);
    });
    it('Saudi readiness: Wave 24 and the Wave 25 case for firms above 375,000 first in 2025 (item 6)', () => {
      expect(e.readiness.applicability.earlier_waves).toMatch(/Wave 25/);
      expect(e.readiness.applicability.earlier_waves).toMatch(/1 February 2027/);
      expect(e.readiness.applicability.earlier_waves).not.toMatch(/earlier wave than Wave 24/);
      expect(a.readiness.applicability.earlier_waves).toMatch(/25/);
      expect(a.readiness.applicability.earlier_waves).toMatch(/2027/);
      expect(e.readiness.ruleRows.SA1).toContain('2024');
      expect(a.readiness.ruleRows.SA1).toContain('2024');
      expect(e.readiness.ruleRows.SA2).toContain('2025');
      expect(a.readiness.ruleRows.SA2).toContain('2025');
    });
    it('Qatar: not a confirmed source, draft law reported (item 7)', () => {
      expect(EINVOICE.QA.source.confidence).toBe('recheck');
      expect(e.readiness.applicability.none_published).toMatch(/draft/i);
      expect(e.readiness.applicability.none_published).toMatch(/May 2026/);
      expect(a.readiness.applicability.none_published).toContain('مشروع قانون');
      expect(e.readiness.ruleRows.values.QA).toMatch(/draft/i);
      expect(a.readiness.ruleRows.values.QA).toContain('مشروع قانون');
      expect(e.readiness.faq[1].a).toMatch(/draft/i);
    });
    it('UAE gratuity: nationals and our assumptions are said (item 11)', () => {
      expect(e.eosb.notModelled.join(' ')).toMatch(/UAE nationals/);
      expect(a.eosb.notModelled.join(' ')).toContain('مواطني الإمارات');
      expect(EOSB.AE.dailySource.confidence).toBe('assumption');
      expect(e.eosb.wageLabel.AE).toMatch(/last/i);
      expect(e.eosb.capped).toMatch(/our assumption/i);
      expect(a.eosb.capped).toContain('افتراض');
    });
    it('Saudi award: probation is listed and no source disagreement is claimed (item 12)', () => {
      expect(e.eosb.notModelled.join(' ')).toMatch(/probation/i);
      expect(a.eosb.notModelled.join(' ')).toContain('التجربة');
      for (const t of [e.eosb.notSupported, e.eosb.faq[1].a]) expect(t).not.toMatch(/disagree|copies we read/i);
      for (const t of [a.eosb.notSupported, a.eosb.faq[1].a]) expect(t).not.toMatch(/تعارض|النسخ التي قرأناها/);
      expect(e.eosb.notSupported).toMatch(/accountant/i);
      expect(e.eosb.notModelled.filter((t) => /unpaid leave/i.test(t))).toHaveLength(1);
    });
    it('currency labels and the required mark come from the copy, not the code (items 17, 18)', () => {
      expect(e.common.currencies).toEqual({ SA: 'SAR', AE: 'AED' });
      expect(a.common.currencies).toEqual({ SA: 'ريال', AE: 'درهم' });
      expect(e.common.requiredLabel).toBeTruthy();
      expect(a.common.requiredLabel).toBeTruthy();
    });
    it('integrations: the status note and answers do not overclaim (item 23)', () => {
      expect(e.integrations.statusNote).toMatch(/payment, store, courier, bank or email/i);
      for (const t of texts(file.en.integrations)) expect(t).not.toMatch(/never as instructions/i);
      for (const t of texts(file.ar.integrations)) expect(t).not.toContain('لا تعليمات');
    });
    it('Arabic nits: no accusative after "no mandate", "ساري" with its vowel, "في موعد أقصاه" for deadlines (item 25)', () => {
      for (const t of texts(file.ar)) {
        expect(t).not.toContain('لا إلزام منشورًا');
        expect(t).not.toMatch(/(^|\s)ساري(\s|$|[.،:؛])/);
        expect(t).not.toMatch(/قبل \d/);
      }
      for (const k of ['integrate', 'appoint', 'implement'] as const) expect(a.readiness.kinds[k]).not.toMatch(/قبل$/);
    });
    it('Arabic rule values carry the same numbers and dates as the code (item 30)', () => {
      const day = (iso: string) => String(Number(iso.slice(8)));
      const year = (iso: string) => iso.slice(0, 4);
      const r = a.readiness.ruleRows.values;
      expect(r.SA1).toContain(day(EINVOICE.SA.wave24.date));
      expect(r.SA1).toContain(year(EINVOICE.SA.wave24.date));
      expect(r.SA2).toContain(day(EINVOICE.SA.wave25.date));
      expect(r.SA2).toContain(year(EINVOICE.SA.wave25.date));
      const [appL, implL] = EINVOICE.AE.large;
      const [appS, implS] = EINVOICE.AE.small;
      for (const m of [appL, implL]) { expect(r.AE1).toContain(day(m.date)); expect(r.AE1).toContain(year(m.date)); }
      for (const m of [appS, implS]) { expect(r.AE2).toContain(day(m.date)); expect(r.AE2).toContain(year(m.date)); }
      expect(r.EG).toContain(day(EINVOICE.EG.inForce.date));
      expect(r.EG).toContain(year(EINVOICE.EG.inForce.date));
      expect(a.eosb.ruleRows.values.AE1).toContain(String(EOSB.AE.firstTierDays));
      expect(a.eosb.ruleRows.values.AE2).toContain(String(EOSB.AE.laterTierDays));
      expect(a.zakat.ruleRows.rateValue).toContain(`${ZAKAT.gregorianDays}/${ZAKAT.hijriDays}`);
      expect(a.zakat.ruleRows.rateValue).toContain(`${ZAKAT.rateBp / 100}%`);
      expect(a.vat.ruleRows.SA).toBeTruthy();
    });
  });
});

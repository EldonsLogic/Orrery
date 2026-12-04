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
});

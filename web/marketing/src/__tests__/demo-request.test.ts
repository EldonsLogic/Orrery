import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it, vi } from 'vitest';
import ar from '../../messages/ar.json';
import en from '../../messages/en.json';
import { CONTACT_EMAIL } from '../site/config';
import { buildDemoMailto, MAILTO_MAX, messageBudget, COMPANY_SIZES, COUNTRIES, LANGUAGES, submitDemoRequest, validateDemoRequest, type DemoRequest } from '../site/demo-request';

const valid: DemoRequest = { name: 'Sara Ali', email: 'sara@example.com', company: 'Example Trading', size: '11-50', country: 'sa', message: '', language: 'ar' };
const labels = {
  subject: 'Seshna demo request', name: 'Name', email: 'Work email', company: 'Company', size: 'Company size', country: 'Country',
  message: 'What you want to see', language: 'Preferred language',
  countries: { sa: 'Saudi Arabia', ae: 'UAE', eg: 'Egypt', qa: 'Qatar', other: 'Other' }, languages: { ar: 'Arabic', en: 'English' },
};

describe('demo request', () => {
  it('accepts a complete request and the optional message may be empty', () => {
    expect(validateDemoRequest(valid)).toEqual({});
  });

  it('flags every missing required field and a malformed email', () => {
    const errors = validateDemoRequest({ name: ' ', email: 'not-an-email', company: '', size: '', country: '', message: '', language: '' });
    expect(errors).toEqual({ name: 'required', email: 'email', company: 'required', size: 'required', country: 'required', language: 'required' });
    expect(validateDemoRequest({ ...valid, email: '' }).email).toBe('required');
  });

  it('offers the sizes, countries and languages the page lists', () => {
    expect([...COMPANY_SIZES]).toEqual(['1-10', '11-50', '51-100', '100+']);
    expect([...COUNTRIES]).toEqual(['sa', 'ae', 'eg', 'qa', 'other']);
    expect([...LANGUAGES]).toEqual(['ar', 'en']);
  });

  it('builds a mailto to the one public address with every value in the body', () => {
    const url = buildDemoMailto({ ...valid, message: 'Stock & invoices' }, labels);
    expect(url.startsWith(`mailto:${CONTACT_EMAIL}?subject=`)).toBe(true);
    const body = decodeURIComponent(url.split('&body=')[1]);
    for (const part of ['Name: Sara Ali', 'Work email: sara@example.com', 'Company: Example Trading', 'Company size: 11-50', 'Country: Saudi Arabia', 'Preferred language: Arabic', 'What you want to see: Stock & invoices']) expect(body).toContain(part);
  });

  it('submits through one function that opens the mailto and sends nothing else', () => {
    const open = vi.fn();
    const result = submitDemoRequest(valid, labels, open);
    expect(result).toEqual({ ok: true });
    expect(open).toHaveBeenCalledTimes(1);
    expect(open.mock.calls[0][0]).toBe(buildDemoMailto(valid, labels));
  });

  it('does not open anything when the request is invalid', () => {
    const open = vi.fn();
    const result = submitDemoRequest({ ...valid, email: 'x' }, labels, open);
    expect(result.ok).toBe(false);
    expect(open).not.toHaveBeenCalled();
  });

  it('joins the body lines with CRLF as RFC 6068 asks', () => {
    expect(buildDemoMailto(valid, labels)).toContain('%0D%0A');
    expect(buildDemoMailto(valid, labels)).not.toMatch(/(?<!%0D)%0A/);
  });

  it.each([['English', 'a'], ['Arabic', 'ع']])('caps a %s message so the link stays within the limit', (_n, unit) => {
    const ok = { ...valid, message: unit.repeat(10) };
    const b = messageBudget(ok, labels);
    expect(b.tooLong).toBe(false);
    expect(buildDemoMailto({ ...ok, message: unit.repeat(b.max) }, labels).length).toBeLessThanOrEqual(MAILTO_MAX);
    const over = { ...valid, message: unit.repeat(b.max + 400) };
    expect(buildDemoMailto(over, labels).length).toBeGreaterThan(MAILTO_MAX);
    const ob = messageBudget(over, labels);
    expect(ob.tooLong).toBe(true);
    expect(buildDemoMailto({ ...over, message: over.message.slice(0, ob.max) }, labels).length).toBeLessThanOrEqual(MAILTO_MAX);
    expect(buildDemoMailto({ ...over, message: over.message.slice(0, ob.max + 1) }, labels).length).toBeGreaterThan(MAILTO_MAX);
  });

  it('Arabic worst case allows far fewer characters than English and is refused with a field error', () => {
    const ar = messageBudget({ ...valid, message: 'ع'.repeat(50) }, labels).max;
    const enMax = messageBudget({ ...valid, message: 'a'.repeat(50) }, labels).max;
    expect(ar).toBeLessThan(enMax / 3);
    const open = vi.fn();
    const result = submitDemoRequest({ ...valid, message: 'ع'.repeat(600) }, labels, open);
    expect(result).toEqual({ ok: false, errors: { message: 'tooLong' } });
    expect(open).not.toHaveBeenCalled();
    expect(submitDemoRequest({ ...valid, message: 'a'.repeat(300) }, labels, open)).toEqual({ ok: true });
  });

  const arLabels = {
    subject: ar.contactPage.form.subject, name: ar.contactPage.form.name, email: ar.contactPage.form.email, company: ar.contactPage.form.company,
    size: ar.contactPage.form.size, country: ar.contactPage.form.country, message: ar.contactPage.form.message, language: ar.contactPage.form.language,
    countries: ar.contactPage.form.countries, languages: ar.contactPage.form.languages,
  };
  const messages: Array<[string, string]> = [
    ['emoji only', '😀'.repeat(900)],
    ['Arabic mixed with emoji', 'مرحبا 😀 نريد عرضا '.repeat(120)],
    ['Arabic followed by emoji', 'ع'.repeat(150) + '😀'.repeat(150)],
    ['ZWJ emoji sequences', '👨‍👩‍👧‍👦'.repeat(150)],
    ['realistic Arabic with newlines, RTL marks, Latin and digits', 'نريد عرضا لـ Seshna\u200F والفواتير 2026\r\nوالمخزون\n'.repeat(60)],
    ['a lone high surrogate', 'ab\uD83D'.repeat(400)],
    ['a lone low surrogate', 'ab\uDE00'.repeat(400)],
  ];
  it.each(messages)('never throws and always cuts on a whole character: %s', (_n, message) => {
    for (const l of [labels, arLabels]) {
      const v = { ...valid, message };
      expect(() => buildDemoMailto(v, l)).not.toThrow();
      const b = messageBudget(v, l);
      const chars = Array.from(message.trim());
      const fit = (n: number) => buildDemoMailto({ ...v, message: chars.slice(0, n).join('') }, l).length;
      expect(b.fieldTooLong).toBeUndefined();
      if (b.tooLong) { expect(fit(b.max)).toBeLessThanOrEqual(MAILTO_MAX); expect(fit(b.max + 1)).toBeGreaterThan(MAILTO_MAX); }
      else expect(fit(chars.length)).toBeLessThanOrEqual(MAILTO_MAX);
      expect(() => submitDemoRequest(v, l, () => {})).not.toThrow();
    }
  });

  it('turns typed line breaks into CRLF', () => {
    const url = buildDemoMailto({ ...valid, message: 'one\ntwo\r\nthree\rfour' }, labels);
    expect(url).toContain('one%0D%0Atwo%0D%0Athree%0D%0Afour');
    expect(url).not.toMatch(/(?<!%0D)%0A/);
  });

  it('shows the real room for an empty Arabic message, not the English estimate', () => {
    const b = messageBudget({ ...valid, message: '' }, arLabels);
    const worst = { ...valid, message: 'ع'.repeat(b.max) };
    expect(buildDemoMailto(worst, arLabels).length).toBeLessThanOrEqual(MAILTO_MAX);
    expect(buildDemoMailto({ ...worst, message: 'ع'.repeat(b.max + 1) }, arLabels).length).toBeGreaterThan(MAILTO_MAX);
  });

  it('names the field that is too long when name and company alone fill the link', () => {
    const long = { ...valid, name: 'س'.repeat(300), company: 'x'.repeat(30), message: '' };
    expect(messageBudget(long, arLabels).fieldTooLong).toBe('name');
    const open = vi.fn();
    expect(submitDemoRequest(long, arLabels, open)).toEqual({ ok: false, errors: { name: 'tooLong' } });
    expect(submitDemoRequest({ ...long, name: 'Sara', company: 'c'.repeat(2500) }, labels, open)).toEqual({ ok: false, errors: { company: 'tooLong' } });
    expect(open).not.toHaveBeenCalled();
  });

  it('has the length messages and the plain button label in both languages', () => {
    for (const m of [en, ar]) {
      const f = m.contactPage.form;
      expect(f.errors.tooLong).toContain('[max]');
      expect(f.errors.fieldTooLong).toBeTruthy();
      expect(f.count).toContain('[used]');
    }
    expect(en.contactPage.form.submit).toBe('Continue in your email app');
  });

  it('keeps the pre-launch note and no network call in the module', () => {
    const src = readFileSync(join(__dirname, '../site/demo-request.ts'), 'utf8');
    expect(src).toMatch(/PRE-LAUNCH/);
    expect(src).not.toMatch(/fetch\(|XMLHttpRequest|sendBeacon|localStorage/);
  });
});

describe('demo form copy', () => {
  it('has labels, errors, options, consent and success text in both languages', () => {
    for (const m of [en, ar]) {
      const f = m.contactPage.form;
      for (const k of ['title', 'name', 'email', 'company', 'size', 'country', 'message', 'optional', 'language', 'choose', 'consent', 'privacy', 'submit', 'successTitle', 'successBody', 'fallback', 'errorsTitle', 'subject'] as const) expect(f[k], k).toBeTruthy();
      for (const c of COUNTRIES) expect(f.countries[c], c).toBeTruthy();
      for (const l of LANGUAGES) expect(f.languages[l], l).toBeTruthy();
      expect(f.errors.required && f.errors.email).toBeTruthy();
      expect(m.contactPage.sees.length).toBeGreaterThanOrEqual(3);
      expect(m.contactPage.sees.length).toBeLessThanOrEqual(4);
    }
  });

  it('wires the form into the contact page with accessible, tokenised markup', () => {
    const form = readFileSync(join(__dirname, '../components/site/DemoForm.tsx'), 'utf8');
    expect(form).toContain('submitDemoRequest');
    expect(form).toContain('htmlFor');
    expect(form).toContain('aria-invalid');
    expect(form).toContain('aria-describedby');
    expect(form).toContain('noValidate');
    expect(form).toContain("autoComplete=\"email\"");
    expect(readFileSync(join(__dirname, '../components/site/ContactPage.tsx'), 'utf8')).toContain('<DemoForm');
  });
});

// Demo request: the one place a "Book a demo" submission is handled (WEB-042).
//
// PRE-LAUNCH (owner: Eldon): today submitDemoRequest only builds a prefilled mailto: to the public address and opens the
// visitor's email app. Nothing is collected, stored or sent from this site. Before launch this function is replaced by a
// real submission, which needs: (1) a backend endpoint or a form service, chosen by Eldon; (2) a consent record (what the
// visitor agreed to, when, which privacy text version); (3) spam protection (for example a challenge or a honeypot plus
// rate limiting); (4) a mailbox or CRM that receives requests and a named person who replies; (5) a privacy-page entry
// naming the processor and how long requests are kept. Keep the call signature so the form needs no change.
import { CONTACT_EMAIL } from './config';

export const COMPANY_SIZES = ['1-10', '11-50', '51-100', '100+'] as const;
export const COUNTRIES = ['sa', 'ae', 'eg', 'qa', 'other'] as const;
export const LANGUAGES = ['ar', 'en'] as const;

export interface DemoRequest {
  name: string; email: string; company: string; size: string; country: string; message: string; language: string;
}
export type DemoField = Exclude<keyof DemoRequest, 'message'>;
export type DemoErrors = Partial<Record<DemoField, 'required' | 'email' | 'tooLong'>> & { message?: 'tooLong' };

export interface DemoLabels {
  subject: string; name: string; email: string; company: string; size: string; country: string; message: string; language: string;
  countries: Record<(typeof COUNTRIES)[number], string>; languages: Record<(typeof LANGUAGES)[number], string>;
}

/** Longest finished mailto link we allow: some systems refuse to open links over about 2,000 characters. */
export const MAILTO_MAX = 2000;

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function validateDemoRequest(v: DemoRequest): DemoErrors {
  const errors: DemoErrors = {};
  for (const f of ['name', 'company', 'size', 'country', 'language'] as const) if (!v[f].trim()) errors[f] = 'required';
  if (!v.email.trim()) errors.email = 'required';
  else if (!EMAIL.test(v.email.trim())) errors.email = 'email';
  return errors;
}

/** Replaces lone surrogates (a half emoji) so encodeURIComponent can never throw. */
const wellFormed = (t: string) => t.replace(/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/g, '\uFFFD');
/** Line breaks the visitor typed become CRLF, as RFC 6068 asks. */
const crlf = (t: string) => t.replace(/\r\n|\r|\n/g, '\r\n');
const enc = (t: string) => encodeURIComponent(wellFormed(t));

export function buildDemoMailto(v: DemoRequest, l: DemoLabels): string {
  const country = (l.countries as Record<string, string>)[v.country] ?? v.country;
  const language = (l.languages as Record<string, string>)[v.language] ?? v.language;
  const message = crlf(v.message.trim());
  const lines = [
    `${l.name}: ${v.name.trim()}`, `${l.email}: ${v.email.trim()}`, `${l.company}: ${v.company.trim()}`, `${l.size}: ${v.size}`,
    `${l.country}: ${country}`, `${l.language}: ${language}`, ...(message ? [`${l.message}: ${message}`] : []),
  ];
  return `mailto:${CONTACT_EMAIL}?subject=${enc(l.subject)}&body=${enc(lines.join('\r\n'))}`;
}

export interface MessageBudget { used: number; max: number; tooLong: boolean; fieldTooLong?: 'name' | 'email' | 'company' }

/**
 * Characters used and the most the message may hold so the finished link stays within MAILTO_MAX (percent-encoding makes
 * Arabic about 6 times longer). Counts and cuts by whole characters (code points), so an emoji is never split. When the
 * other fields alone fill the link, the longest of name, email and company is named instead.
 */
export function messageBudget(v: DemoRequest, l: DemoLabels): MessageBudget {
  const chars = Array.from(v.message.trim());
  const len = (n: number) => { try { return buildDemoMailto({ ...v, message: chars.slice(0, n).join('') }, l).length; } catch { return Infinity; } };
  if (len(0) > MAILTO_MAX) {
    const size = (f: 'name' | 'email' | 'company') => enc(v[f]).length;
    const fieldTooLong = (['name', 'email', 'company'] as const).reduce((a, b) => (size(b) > size(a) ? b : a));
    return { used: chars.length, max: 0, tooLong: true, fieldTooLong };
  }
  if (len(chars.length) > MAILTO_MAX) {
    let lo = 0, hi = chars.length;
    while (lo < hi) { const mid = Math.ceil((lo + hi) / 2); if (len(mid) <= MAILTO_MAX) lo = mid; else hi = mid - 1; }
    return { used: chars.length, max: lo, tooLong: true };
  }
  if (chars.length) {
    // Cost of one more character is what the typed text costs.
    const sample = chars.join('');
    const perChar = enc(sample).length / chars.length;
    return { used: chars.length, max: chars.length + Math.max(0, Math.floor((MAILTO_MAX - len(chars.length)) / perChar)), tooLong: false };
  }
  // Empty message: the first character also adds the message line, so test whole runs of the page's own script.
  const unit = /[\u0600-\u06FF]/.test(l.message) ? '\u0639' : 'a';
  const fits = (n: number) => buildDemoMailto({ ...v, message: unit.repeat(n) }, l).length <= MAILTO_MAX;
  let lo = 0, hi = MAILTO_MAX;
  while (lo < hi) { const mid = Math.ceil((lo + hi) / 2); if (fits(mid)) lo = mid; else hi = mid - 1; }
  return { used: 0, max: lo, tooLong: false };
}

const openMail = (url: string) => { window.location.href = url; };

export function submitDemoRequest(v: DemoRequest, l: DemoLabels, open: (url: string) => void = openMail): { ok: true } | { ok: false; errors: DemoErrors } {
  const errors = validateDemoRequest(v);
  if (!Object.keys(errors).length) {
    const b = messageBudget(v, l);
    if (b.fieldTooLong) errors[b.fieldTooLong] = 'tooLong';
    else if (b.tooLong) errors.message = 'tooLong';
  }
  if (Object.keys(errors).length) return { ok: false, errors };
  open(buildDemoMailto(v, l));
  return { ok: true };
}

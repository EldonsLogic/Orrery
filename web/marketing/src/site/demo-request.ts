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
export type DemoErrors = Partial<Record<DemoField, 'required' | 'email'>>;

export interface DemoLabels {
  subject: string; name: string; email: string; company: string; size: string; country: string; message: string; language: string;
  countries: Record<(typeof COUNTRIES)[number], string>; languages: Record<(typeof LANGUAGES)[number], string>;
}

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function validateDemoRequest(v: DemoRequest): DemoErrors {
  const errors: DemoErrors = {};
  for (const f of ['name', 'company', 'size', 'country', 'language'] as const) if (!v[f].trim()) errors[f] = 'required';
  if (!v.email.trim()) errors.email = 'required';
  else if (!EMAIL.test(v.email.trim())) errors.email = 'email';
  return errors;
}

export function buildDemoMailto(v: DemoRequest, l: DemoLabels): string {
  const country = (l.countries as Record<string, string>)[v.country] ?? v.country;
  const language = (l.languages as Record<string, string>)[v.language] ?? v.language;
  const lines = [
    `${l.name}: ${v.name.trim()}`, `${l.email}: ${v.email.trim()}`, `${l.company}: ${v.company.trim()}`, `${l.size}: ${v.size}`,
    `${l.country}: ${country}`, `${l.language}: ${language}`, ...(v.message.trim() ? [`${l.message}: ${v.message.trim()}`] : []),
  ];
  return `mailto:${CONTACT_EMAIL}?subject=${encodeURIComponent(l.subject)}&body=${encodeURIComponent(lines.join('\n'))}`;
}

const openMail = (url: string) => { window.location.href = url; };

export function submitDemoRequest(v: DemoRequest, l: DemoLabels, open: (url: string) => void = openMail): { ok: true } | { ok: false; errors: DemoErrors } {
  const errors = validateDemoRequest(v);
  if (Object.keys(errors).length) return { ok: false, errors };
  open(buildDemoMailto(v, l));
  return { ok: true };
}

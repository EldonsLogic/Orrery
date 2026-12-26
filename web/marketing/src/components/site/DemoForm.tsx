'use client';

import { useEffect, useRef, useState, type FormEvent } from 'react';
import { COMPANY_SIZES, COUNTRIES, LANGUAGES, messageBudget, submitDemoRequest, type DemoErrors, type DemoField, type DemoLabels, type DemoRequest } from '../../site/demo-request';

export interface DemoFormText {
  title: string; name: string; email: string; company: string; size: string; country: string; message: string; optional: string;
  language: string; choose: string; consent: string; privacy: string; submit: string; errorsTitle: string; subject: string;
  sizes: Record<string, string>; countries: Record<string, string>; languages: Record<string, string>;
  errors: { required: string; email: string; tooLong: string; fieldTooLong: string }; count: string; successTitle: string; successBody: string; fallback: string;
}

const EMPTY: DemoRequest = { name: '', email: '', company: '', size: '', country: '', message: '', language: '' };

/** Complete "Book a demo" form. Submission goes through submitDemoRequest only (see site/demo-request.ts, pre-launch note). */
export function DemoForm({ text, email, privacyHref, locale }: { text: DemoFormText; email: string; privacyHref?: string; locale: 'ar' | 'en' }) {
  const [values, setValues] = useState<DemoRequest>({ ...EMPTY, language: locale });
  const [errors, setErrors] = useState<DemoErrors>({});
  const [sent, setSent] = useState(false);
  const [sentCount, setSentCount] = useState(0);
  const messageRef = useRef<HTMLTextAreaElement>(null);
  const doneRef = useRef<HTMLDivElement>(null);
  const refs = useRef<Partial<Record<DemoField, HTMLElement | null>>>({});
  const labels: DemoLabels = {
    subject: text.subject, name: text.name, email: text.email, company: text.company, size: text.size, country: text.country,
    message: text.message, language: text.language, countries: text.countries as DemoLabels['countries'], languages: text.languages as DemoLabels['languages'],
  };
  const set = (field: keyof DemoRequest, value: string) => {
    setValues((v) => ({ ...v, [field]: value }));
    if (field !== 'message' && errors[field]) setErrors((e) => ({ ...e, [field]: undefined }));
  };
  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    const result = submitDemoRequest(values, labels);
    if (result.ok) { setErrors({}); setSent(true); setSentCount((n) => n + 1); return; }
    setSent(false);
    setErrors(result.errors);
    const first = (['name', 'email', 'company', 'size', 'country', 'language'] as const).find((f) => result.errors[f]);
    if (first) refs.current[first]?.focus();
    else if (result.errors.message) messageRef.current?.focus();
  };
  useEffect(() => { if (sentCount) doneRef.current?.focus(); }, [sentCount]);
  const message = (f: DemoField) => (errors[f] === 'tooLong' ? text.errors.fieldTooLong : errors[f] ? text.errors[errors[f] as 'required' | 'email'] : '');
  const field = (f: DemoField, label: string, control: (props: Record<string, unknown>) => React.ReactNode) => (
    <div className="s-field" data-invalid={Boolean(errors[f])}>
      <label htmlFor={`demo-${f}`}>{label}</label>
      {control({ id: `demo-${f}`, 'aria-invalid': Boolean(errors[f]), 'aria-describedby': errors[f] ? `demo-${f}-error` : undefined, 'aria-required': true, ref: (el: HTMLElement | null) => { refs.current[f] = el; } })}
      {errors[f] && <p className="s-field-error" id={`demo-${f}-error`}>{message(f)}</p>}
    </div>
  );
  const select = (f: 'size' | 'country' | 'language', options: readonly string[], names: (o: string) => string) => (props: Record<string, unknown>) => (
    <select {...props} value={values[f]} onChange={(e) => set(f, e.target.value)}>
      <option value="">{text.choose}</option>
      {options.map((o) => <option key={o} value={o}>{names(o)}</option>)}
    </select>
  );

  const count = Object.values(errors).filter(Boolean).length;
  const budget = messageBudget(values, labels);
  const fill = (template: string) => template.replace('[used]', String(budget.used)).replace('[max]', String(budget.max));
  return (
    <div className="s-demo-stack">
      {sent && (
        <div className="s-demo-done" role="status" tabIndex={-1} ref={doneRef}>
          <h2 className="s-h3">{text.successTitle}</h2>
          <p>{text.successBody} <a href={`mailto:${email}`} dir="ltr">{email}</a> {text.fallback}</p>
        </div>
      )}
    <form className="s-demo-form" onSubmit={onSubmit} noValidate aria-labelledby="demo-form-title">
      <h2 className="s-h3" id="demo-form-title">{text.title}</h2>
      {count > 0 && <p className="s-form-alert" role="alert">{text.errorsTitle}</p>}
      <div className="s-demo-grid">
        {field('name', text.name, (p) => <input type="text" autoComplete="name" {...p} value={values.name} onChange={(e) => set('name', e.target.value)} />)}
        {field('email', text.email, (p) => <input type="email" autoComplete="email" inputMode="email" dir="ltr" {...p} value={values.email} onChange={(e) => set('email', e.target.value)} />)}
        {field('company', text.company, (p) => <input type="text" autoComplete="organization" {...p} value={values.company} onChange={(e) => set('company', e.target.value)} />)}
        {field('size', text.size, select('size', COMPANY_SIZES, (o) => text.sizes[o]))}
        {field('country', text.country, select('country', COUNTRIES, (o) => text.countries[o]))}
        {field('language', text.language, select('language', LANGUAGES, (o) => text.languages[o]))}
      </div>
      <div className="s-field">
        <label htmlFor="demo-message">{text.message} <span className="s-field-optional">({text.optional})</span></label>
        <textarea id="demo-message" rows={4} ref={messageRef} value={values.message} onChange={(e) => { set('message', e.target.value); if (errors.message) setErrors((x) => ({ ...x, message: undefined })); }}
          aria-invalid={Boolean(errors.message) || (budget.tooLong && !budget.fieldTooLong)} aria-describedby={errors.message || (budget.tooLong && !budget.fieldTooLong) ? 'demo-message-error demo-message-count' : 'demo-message-count'} />
        {(errors.message || (budget.tooLong && !budget.fieldTooLong)) && <p className="s-field-error" id="demo-message-error">{fill(text.errors.tooLong)}</p>}
        {!budget.fieldTooLong && <p className="s-field-count" id="demo-message-count">{fill(text.count)}</p>}
      </div>
      <p className="s-demo-consent">{text.consent}{privacyHref && <> <a href={privacyHref}>{text.privacy}</a></>}</p>
      <button type="submit" className="s-btn s-btn-primary">{text.submit}</button>
    </form>
    </div>
  );
}

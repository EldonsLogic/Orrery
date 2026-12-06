'use client';

import type { ReactNode } from 'react';

// Small form pieces shared by the four tool widgets. Every control has a visible label, a hint tied by
// aria-describedby, and an error that is announced and linked (WCAG 2.2: 1.3.1, 3.3.1, 3.3.2, 4.1.2).
export function NumberField({ id, label, hint, value, onChange, error, optional, optionalLabel, required, requiredLabel }: {
  id: string; label: string; hint?: string; value: string; onChange: (v: string) => void; error?: string | null; optional?: boolean; optionalLabel?: string;
  required?: boolean; requiredLabel?: string;
}) {
  const describedBy = [hint ? `${id}-hint` : '', error ? `${id}-err` : ''].filter(Boolean).join(' ') || undefined;
  return (
    <div className="t-field">
      <label htmlFor={id} className="t-label">{label}{optional && optionalLabel ? <span className="t-opt"> ({optionalLabel})</span> : null}{required && requiredLabel ? <span className="t-opt"> ({requiredLabel})</span> : null}</label>
      {hint && <p id={`${id}-hint`} className="t-hint">{hint}</p>}
      <input
        id={id} className="t-input" type="text" inputMode="decimal" autoComplete="off" spellCheck={false}
        value={value} onChange={(e) => onChange(e.target.value)} aria-invalid={error ? true : undefined} aria-required={required ? true : undefined} aria-describedby={describedBy}
      />
      {error && <p id={`${id}-err`} className="t-error" role="alert">{error}</p>}
    </div>
  );
}

export function Choice<T extends string>({ name, legend, value, onChange, options }: {
  name: string; legend: string; value: T; onChange: (v: T) => void; options: { value: T; label: string }[];
}) {
  return (
    <fieldset className="t-field t-choice">
      <legend className="t-label">{legend}</legend>
      <div className="t-choices">
        {options.map((o) => (
          <label key={o.value} className="t-radio">
            <input type="radio" name={name} value={o.value} checked={value === o.value} onChange={() => onChange(o.value)} />
            <span>{o.label}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function Result({ title, children, live = true }: { title: string; children: ReactNode; live?: boolean }) {
  return (
    <section className="t-result" aria-label={title}>
      <h2 className="t-result-title">{title}</h2>
      <div role={live ? 'status' : undefined} aria-live={live ? 'polite' : undefined}>{children}</div>
    </section>
  );
}

export function Rows({ rows }: { rows: { label: string; value: string; total?: boolean }[] }) {
  return (
    <dl className="t-rows">
      {rows.map((r) => (
        <div key={r.label} className="t-row" data-total={r.total ? 'true' : undefined}>
          <dt>{r.label}</dt>
          <dd dir="auto">{r.value}</dd>
        </div>
      ))}
    </dl>
  );
}

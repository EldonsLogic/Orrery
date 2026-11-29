import { Fragment, useEffect, useRef, useState, type CSSProperties } from 'react';
import { t } from './content';
import { usePreferences } from './preferences';

/** Per-word stagger (ms) for headings and for body text. Sections finish in about two seconds. */
export const HEAD_MS = 40, BODY_MS = 22;

/**
 * Plays once when the observed block first enters view (threshold 0, so tall blocks on phones
 * still trigger) and reports when the stream has finished. After that, text shows instantly.
 */
export function useGenerate<T extends HTMLElement>(durationMs: number) {
  const ref = useRef<T>(null);
  const [revealed, setRevealed] = useState(false);
  const [done, setDone] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el || revealed) return;
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) { setRevealed(true); setDone(true); return; }
    const observer = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return;
      observer.disconnect();
      setRevealed(true);
    }, { threshold: 0, rootMargin: '0px 0px -12% 0px' });
    observer.observe(el);
    // Fallback for blocks already on screen at load, when the first observer callback can arrive
    // before layout settles (initial scroll restoration, late fonts).
    const check = () => { const r = el.getBoundingClientRect(); if (r.top < innerHeight * .88 && r.bottom > 0) { observer.disconnect(); setRevealed(true); } };
    const frame = requestAnimationFrame(() => requestAnimationFrame(check));
    const late = window.setTimeout(check, 600);
    return () => { observer.disconnect(); cancelAnimationFrame(frame); clearTimeout(late); };
  }, [revealed]);
  useEffect(() => {
    if (!revealed || done) return;
    const timer = window.setTimeout(() => setDone(true), Math.min(durationMs, 3200));
    return () => clearTimeout(timer);
  }, [revealed, done, durationMs]);
  return { ref, done, className: `js-gen${revealed ? ' revealed' : ''}${done ? ' gen-done' : ''}` };
}

/**
 * Text that streams in word by word. Every word stays in the DOM (readable by search and
 * screen readers); only its opacity animates. `base` delays the stream; `\n` becomes a line break.
 */
export function Gen({ text, base = 0, step }: { text: string; base?: number; step?: number }) {
  let i = 0;
  const lines = text.split('\n');
  return <>{lines.map((line, li) => <Fragment key={li}>{li > 0 && <br/>}{line.split(/(\s+)/).map((part, index) => /^\s+$/.test(part) || !part ? part : <span key={index} className="gen-word" style={{ '--i': i++, '--base': `${base}ms`, ...(step ? { '--step': `${step}ms` } : {}) } as CSSProperties}>{part}</span>)}</Fragment>)}</>;
}

/** Number of words, to chain one stream after another. */
export const words = (text: string) => text.split(/\s+/).filter(Boolean).length;

/** a2ui-style surface tag: optional section number, then "Seshna · composing" while streaming, "Seshna · ready" after. */
export function GenTag({ index }: { index?: number }) {
  const locale = usePreferences(s => s.locale);
  return <span className="gen-tag" aria-hidden="true">{index !== undefined && <span className="gen-index" dir="ltr">{String(index).padStart(2, '0')}</span>}<span className="composing-dot"/><bdi>Seshna</bdi>&nbsp;·&nbsp;<span className="doing-label">{t(locale, 'ui.generating')}</span><span className="done-label">{t(locale, 'ui.generated')}</span></span>;
}

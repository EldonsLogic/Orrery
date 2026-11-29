'use client';

import { Fragment, type CSSProperties } from 'react';
import { useT } from './HomeContext';
import { useGenerate } from './hooks';

/** Per-word stagger (ms) for headings and for body text. Sections finish in about two seconds. */
export const HEAD_MS = 40, BODY_MS = 22;
/** Number of words, to chain one stream after another. */
export const words = (text: string) => text.split(/\s+/).filter(Boolean).length;

/**
 * Text that streams in word by word. Every word stays in the DOM (readable by search and screen readers); only its
 * opacity animates. `base` delays the stream; `\n` becomes a line break.
 */
export function Gen({ text, base = 0, step }: { text: string; base?: number; step?: number }) {
  let i = 0;
  return <>{text.split('\n').map((line, li) => (
    <Fragment key={li}>{li > 0 && <br />}{line.split(/(\s+)/).map((part, index) =>
      /^\s+$/.test(part) || !part ? part : <span key={index} className="gen-word" style={{ '--i': i++, '--base': `${base}ms`, ...(step ? { '--step': `${step}ms` } : {}) } as CSSProperties}>{part}</span>)}</Fragment>
  ))}</>;
}

/** Surface tag: optional section number, then "Seshna · composing" while streaming, "Seshna · ready" after. */
export function GenTag({ index }: { index?: number }) {
  const t = useT();
  return (
    <span className="gen-tag" aria-hidden="true">
      {index !== undefined && <span className="gen-index" dir="ltr">{String(index).padStart(2, '0')}</span>}
      <span className="composing-dot" /><bdi>Seshna</bdi>&nbsp;·&nbsp;
      <span className="doing-label">{t('ui.generating')}</span><span className="done-label">{t('ui.generated')}</span>
    </span>
  );
}

/** Heading block that streams once: tag, title, then description. */
export function GenHeading({ title, description, index, className = 'h-heading', as: Title = 'h2' }: {
  title: string; description: string; index?: number; className?: string; as?: 'h2' | 'h3';
}) {
  const gen = useGenerate<HTMLDivElement>(words(title) * HEAD_MS + words(description) * BODY_MS + 500);
  return (
    <div ref={gen.ref} className={`${className} ${gen.className}`}>
      <GenTag index={index} />
      <Title className="s-h2"><Gen text={title} /></Title>
      <p><Gen text={description} base={words(title) * HEAD_MS} /></p>
    </div>
  );
}

'use client';

import type { CSSProperties } from 'react';
import { Check } from 'lucide-react';
import { Gen, GenTag } from './Gen';
import { useT } from './HomeContext';
import { useGenerate } from './hooks';
import { Mark } from './Mark';

/** Closing: the tagline writes itself, then the call to action. */
export function Closing() {
  const t = useT();
  const gen = useGenerate<HTMLDivElement>(2400);
  const lines = [1, 2].map((n) => t(`closing.l${n}`));
  return (
    <section className="h-closing">
      <div ref={gen.ref} className={`s-container ${gen.className}`}>
        <Mark size={42} /><GenTag />
        <p className="h-closing-lines">{lines.map((line, i) => <span key={i} style={{ '--n': i } as CSSProperties}><Gen text={line} base={i * 420} step={60} /></span>)}</p>
        <h2 className="s-h2"><Gen text={t('cta.title')} base={1300} /></h2>
        <p className="h-closing-text"><Gen text={t('cta.description')} base={1700} /></p>
        <a className="s-btn s-btn-primary" href="#setup">{t('ui.explore')}</a>
        <div className="h-closing-note"><Check size={14} />{t('hero.benefit2')}</div>
      </div>
    </section>
  );
}

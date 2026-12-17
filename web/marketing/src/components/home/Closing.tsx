'use client';

import { Gen } from './Gen';
import { useHome, useT } from './HomeContext';
import { useGenerate } from './hooks';
import { Mark } from './Mark';
import { pathFor } from '../../site/seo';

/** Conversion: one action, to the contact page. */
export function Closing() {
  const t = useT();
  const { locale } = useHome();
  const gen = useGenerate<HTMLDivElement>(1400);
  return (
    <section id="start" className="h-closing">
      <div ref={gen.ref} className={`s-container ${gen.className}`}>
        <Mark size={56} />
        <h2 className="s-h2"><Gen text={t('cta.title')} /></h2>
        <p className="h-closing-text"><Gen text={t('cta.description')} base={500} /></p>
        <a className="s-btn s-btn-primary" href={pathFor(locale, 'contact')}>{t('cta.button')}</a>
      </div>
    </section>
  );
}

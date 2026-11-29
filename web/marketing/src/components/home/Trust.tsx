'use client';

import type { CSSProperties } from 'react';
import { ChevronDown, Globe2, ShieldCheck, Users } from 'lucide-react';
import { FAQ_IDS, TRUST_IDS } from '../../site/home';
import { BODY_MS, Gen, GenHeading, words } from './Gen';
import { useT } from './HomeContext';
import { useGenerate } from './hooks';
import { TrustPipeline } from './TrustPipeline';

const ICONS = [ShieldCheck, Users, Globe2];

/** Human control and bilingual work are explained without unsupported certifications. The FAQ is native details. */
export function Trust() {
  const t = useT();
  const cards = useGenerate<HTMLDivElement>(1600);
  const faq = useGenerate<HTMLHeadingElement>(900);
  return (
    <section id="trust" className="h-section h-trust">
      <div className="s-container">
        <GenHeading title={t('trust.title')} description={t('trust.description')} chapter="trust" lead={t('chapter.trust.lead')} />
        <TrustPipeline />
        <div ref={cards.ref} className={`h-trust-items ${cards.className}`}>{TRUST_IDS.map((id, index) => {
          const Icon = ICONS[index], base = index * 120, heading = t(`trust.${id}.title`);
          return (
            <article key={id} className="gen-card" style={{ '--base': `${base}ms` } as CSSProperties}>
              <Icon size={25} />
              <h3 className="s-h3"><Gen text={heading} base={base} /></h3>
              <p><Gen text={t(`trust.${id}.description`)} base={base + words(heading) * BODY_MS} /></p>
            </article>
          );
        })}</div>
        <div className="h-faq-layout">
          <h3 ref={faq.ref} className={`s-h3 ${faq.className}`}><Gen text={t('faq.title')} /></h3>
          <div className="h-faq-list">{FAQ_IDS.map((id) => (
            <details className="h-faq-item" name="faq" key={id}>
              <summary>{t(`faq.${id}.title`)}<ChevronDown size={17} /></summary>
              <p>{t(`faq.${id}.description`)}</p>
            </details>
          ))}</div>
        </div>
      </div>
    </section>
  );
}

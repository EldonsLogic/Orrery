'use client';

import type { CSSProperties } from 'react';
import { Globe2, ShieldCheck, Users } from 'lucide-react';
import { TRUST_IDS } from '../../site/home';
import { BODY_MS, Gen, GenHeading, words } from './Gen';
import { useT } from './HomeContext';
import { useGenerate } from './hooks';
import { TrustPipeline } from './TrustPipeline';

const ICONS = [ShieldCheck, Users, Globe2];

/** Human control, roles, fixed-rule maths and regional readiness, explained without unsupported certifications. */
export function Trust() {
  const t = useT();
  const cards = useGenerate<HTMLDivElement>(1600);
  return (
    <section id="trust" className="h-section h-trust">
      <div className="s-container">
        <GenHeading title={t('trust.title')} description={t('trust.description')} />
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
      </div>
    </section>
  );
}

'use client';

import { ChevronDown } from 'lucide-react';
import { CONTACT_EMAIL } from '../../site/config';
import { FAQ_EMAIL_IDS, FAQ_IDS } from '../../site/home';
import { Gen } from './Gen';
import { useT } from './HomeContext';
import { useGenerate } from './hooks';

/** Practical purchasing questions as native details. Answers that depend on the company end with the public address. */
export function Faq() {
  const t = useT();
  const heading = useGenerate<HTMLHeadingElement>(900);
  return (
    <section id="faq" className="h-section h-faq">
      <div className="s-container">
        <div className="h-faq-layout">
          <h2 ref={heading.ref} className={`s-h2 ${heading.className}`}><Gen text={t('faq.title')} /></h2>
          <div className="h-faq-list">{FAQ_IDS.map((id) => (
            <details className="h-faq-item" name="faq" key={id}>
              <summary>{t(`faq.${id}.title`)}<ChevronDown size={17} /></summary>
              <p>{t(`faq.${id}.description`)}{FAQ_EMAIL_IDS.includes(id) && <> <a href={`mailto:${CONTACT_EMAIL}`} dir="ltr">{CONTACT_EMAIL}</a></>}</p>
            </details>
          ))}</div>
        </div>
      </div>
    </section>
  );
}

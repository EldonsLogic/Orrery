'use client';

import { ArrowUp, Sparkles } from 'lucide-react';
import { useT } from './HomeContext';
import { Mark } from './Mark';

/** A sample Ask Seshna exchange, shown finished: one request and its reply. Sample data, no interaction needed. */
export function HeroAsk() {
  const t = useT();
  return (
    <div className="h-ask" aria-hidden="true">
      <div className="h-ask-bar">
        <Mark size={16} />
        <span className="h-ask-label">{t('hero.ask.label')}</span>
        <bdi dir="auto" className="h-ask-text">{t('hero.ask.p1')}</bdi>
        <span className="h-send"><ArrowUp size={14} /></span>
      </div>
      <div className="h-ask-result in"><Sparkles size={13} /><span>{t('hero.ask.r1')}</span></div>
    </div>
  );
}

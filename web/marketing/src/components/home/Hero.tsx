'use client';

import { ArrowRight, Pause, Play } from 'lucide-react';
import { Gen, HEAD_MS, words } from './Gen';
import { HeroAsk } from './HeroAsk';
import { HeroField } from './HeroField';
import { useHome, useT } from './HomeContext';
import { useGenerate } from './hooks';

/** One static hero: headline, supporting line, two actions and one animated product preview (sample data). */
export function Hero() {
  const t = useT();
  const { paused, toggleMotion } = useHome();
  const gen = useGenerate<HTMLDivElement>(2000);
  return (
    <section id="hero" className="h-hero" aria-label={t('hero.line1')}>
      <div className="h-hero-card">
        <HeroField active />
        <div ref={gen.ref} className={`h-hero-content ${gen.className}`}>
          <p className="h-hero-eyebrow">{t('hero.eyebrow')}</p>
          <h1 className="s-h1"><Gen text={t('hero.line1')} base={150} /></h1>
          <p className="h-hero-description"><Gen text={t('hero.description')} base={150 + words(t('hero.line1')) * HEAD_MS} /></p>
          <div className="h-hero-actions">
            <a className="s-btn s-btn-primary" href="#setup">{t('hero.cta')}</a>
            <a className="s-btn s-btn-secondary" href="#daily">{t('nav.daily')}<ArrowRight className="h-link-arrow" size={15} /></a>
          </div>
          <HeroAsk />
          <span className="h-hero-note">{t('hero.note')}</span>
          <button className="h-motion-toggle" aria-pressed={paused} onClick={toggleMotion}>{paused ? <Play size={13} /> : <Pause size={13} />}<span>{t(paused ? 'ui.resumeMotion' : 'ui.pauseMotion')}</span></button>
        </div>
      </div>
    </section>
  );
}

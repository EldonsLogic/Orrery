'use client';

import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';
import { ArrowRight, ChevronLeft, ChevronRight, Pause, Play } from 'lucide-react';
import { HeroAsk } from './HeroAsk';
import { HeroField } from './HeroField';
import { useHome, useT } from './HomeContext';
import { AUTOPLAY_MS, autoplayRunning, nextIndex, SLIDE_COUNT, stepForKey, swipeStep } from './heroSlider';
import { reducedMotion } from './hooks';

/** Slide texts: the headline, one supporting line and the sample exchange shown in the Ask Seshna box. */
const SLIDES = [
  { title: 'hero.line1', description: 'hero.description', prompt: 'hero.ask.p1', result: 'hero.ask.r1' },
  { title: 'hero.s2.title', description: 'hero.s2.description', prompt: 'hero.s2.prompt', result: 'hero.s2.result' },
  { title: 'hero.s3.title', description: 'hero.s3.description', prompt: 'hero.s3.prompt', result: 'hero.s3.result' },
] as const;

/**
 * Hero slider: three slides, each one message with its own finished sample exchange. It advances every few seconds
 * while the visitor hovers or focuses it, and after a touch or Pause it stays stopped until Play is pressed. Reduced motion never
 * autoplays. Inactive slides are inert and hidden from assistive technology; all three are in the server HTML.
 */
export function Hero() {
  const t = useT();
  const { paused, toggleMotion, pause, rtl } = useHome();
  const [active, setActive] = useState(0);
  const [reduced, setReduced] = useState(false);
  const [hidden, setHidden] = useState(false);
  const [held, setHeld] = useState({ hover: false, focus: false });
  const [onScreen, setOnScreen] = useState(true);
  const section = useRef<HTMLElement>(null);
  const swipe = useRef<{ x: number; y: number } | null>(null);
  const running = autoplayRunning({ paused, held: held.hover || held.focus, reduced, hidden, onScreen });

  useEffect(() => {
    setReduced(reducedMotion());
    const onVisibility = () => setHidden(document.hidden);
    onVisibility();
    document.addEventListener('visibilitychange', onVisibility);
    // Until the observer reports, the hero counts as on screen, so a page it cannot observe still plays.
    const observer = new IntersectionObserver(([entry]) => setOnScreen(entry.isIntersecting), { threshold: 0.2 });
    if (section.current) observer.observe(section.current);
    return () => { document.removeEventListener('visibilitychange', onVisibility); observer.disconnect(); };
  }, []);
  useEffect(() => {
    if (!running) return;
    const timer = window.setTimeout(() => setActive((a) => nextIndex(a, 1)), AUTOPLAY_MS);
    return () => clearTimeout(timer);
  }, [running, active]);

  const go = (step: number) => { pause(); setActive((a) => nextIndex(a, step)); };
  const goTo = (index: number) => { pause(); setActive(index); };
  const onKeyDown = (event: KeyboardEvent) => {
    const step = stepForKey(event.key, rtl);
    if (step) { event.preventDefault(); go(step); }
  };
  const onPointerDown = (event: PointerEvent) => {
    if (event.pointerType !== 'mouse') pause();
    swipe.current = event.pointerType === 'mouse' ? null : { x: event.clientX, y: event.clientY };
  };
  const onPointerUp = (event: PointerEvent) => {
    const start = swipe.current; swipe.current = null;
    const step = start ? swipeStep(event.clientX - start.x, event.clientY - start.y, rtl) : 0;
    if (step) go(step);
  };

  return (
    <section ref={section} id="hero" className="h-hero" aria-roledescription={t('ui.carousel')} aria-label={t('hero.line1')} onKeyDown={onKeyDown}
      onPointerEnter={(event) => { if (event.pointerType === 'mouse') setHeld((h) => ({ ...h, hover: true })); }}
      onPointerLeave={() => setHeld((h) => ({ ...h, hover: false }))}
      onFocus={(event) => { if ((event.target as HTMLElement).matches(':focus-visible')) setHeld((h) => ({ ...h, focus: true })); }}
      onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node)) setHeld((h) => ({ ...h, focus: false })); }}>
      <div className="h-hero-card" onPointerDown={onPointerDown} onPointerUp={onPointerUp} onPointerCancel={() => { swipe.current = null; }}>
        <HeroField active />
        <div className="h-hero-content">
          <p className="h-hero-eyebrow">{t('hero.eyebrow')}</p>
          <div className="h-hero-slides" aria-live={running ? 'off' : 'polite'}>{SLIDES.map((slide, i) => {
            const on = i === active, Title = i === 0 ? 'h1' : 'h2';
            return (
              <div key={slide.title} className="h-hero-slide" data-active={on} role="group" aria-roledescription={t('ui.slide')}
                aria-label={t('ui.slideOf').replace('{n}', String(i + 1)).replace('{total}', String(SLIDE_COUNT))} inert={!on} aria-hidden={on ? undefined : true}>
                <Title className="s-h1">{t(slide.title)}</Title>
                <p className="h-hero-description">{t(slide.description)}</p>
                <div className="h-hero-actions">
                  <a className="s-btn s-btn-primary" href="#setup">{t('hero.cta')}<ArrowRight className="h-link-arrow" size={15} /></a>
                  <a className="s-btn s-btn-secondary" href="#daily">{t('hero.secondary')}<ArrowRight className="h-link-arrow" size={15} /></a>
                </div>
                <HeroAsk prompt={t(slide.prompt)} result={t(slide.result)} active={on} />
              </div>
            );
          })}</div>
          <span className="h-hero-note">{t('hero.note')}</span>
          <div className="h-hero-controls">
            <button className="h-carousel-arrow" aria-label={t('ui.prevSlide')} onClick={() => go(-1)}><ChevronLeft size={18} /></button>
            <div className="h-dots">{SLIDES.map((slide, i) => (
              <button key={slide.title} className="h-dot" aria-label={t('ui.slideOf').replace('{n}', String(i + 1)).replace('{total}', String(SLIDE_COUNT))}
                aria-current={i === active ? 'true' : undefined} onClick={() => goTo(i)} />
            ))}</div>
            <button className="h-carousel-arrow" aria-label={t('ui.nextSlide')} onClick={() => go(1)}><ChevronRight size={18} /></button>
            {!reduced && <button className="h-carousel-arrow" aria-label={t(paused ? 'ui.playSlideshow' : 'ui.pauseSlideshow')} title={t(paused ? 'ui.playSlideshow' : 'ui.pauseSlideshow')} onClick={toggleMotion}>{paused ? <Play size={14} /> : <Pause size={14} />}</button>}
          </div>
        </div>
      </div>
    </section>
  );
}

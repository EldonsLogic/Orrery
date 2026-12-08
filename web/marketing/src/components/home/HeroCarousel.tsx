'use client';

import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent } from 'react';
import { ArrowRight, ChevronLeft, ChevronRight, Globe2, Layers3, LayoutDashboard, Pause, Play, ShieldCheck } from 'lucide-react';
import { DotArt } from './DotArt';
import { Gen, HEAD_MS, words } from './Gen';
import { HeroAsk } from './HeroAsk';
import { HeroField } from './HeroField';
import { useHome, useT } from './HomeContext';
import { useGenerate } from './hooks';

type SlideId = 'intro' | 'brand' | 'setup' | 'daily' | 'trust';
const SLIDES: SlideId[] = ['intro', 'brand', 'setup', 'daily', 'trust'];
/** Time each card stays before the carousel moves on (also the progress bar's duration). */
const AUTOPLAY_MS = 7000;
const lines = (text: string) => text.split('\n').flatMap((line, i) => (i ? [<br key={i} />, line] : [line]));

/**
 * Hero carousel: large cards with peeked neighbours. It loops and moves on by itself; the motion control, hover,
 * keyboard focus (not a mouse click), an offscreen hero and reduced motion all hold it. It follows reading direction
 * (in Arabic the next card sits on the left). All five cards are in the server HTML; the inactive ones are inert.
 */
export function HeroCarousel() {
  const t = useT();
  const { rtl, paused, toggleMotion } = useHome();
  const gen = useGenerate<HTMLDivElement>(2000);
  const [active, setActive] = useState(0);
  const [mounted, setMounted] = useState(false);
  const [held, setHeld] = useState({ hover: false, focus: false });
  const [onScreen, setOnScreen] = useState(true);
  const sectionRef = useRef<HTMLElement>(null);
  const n = SLIDES.length, dir = rtl ? -1 : 1;
  // Position relative to the active card: negative before, 0 active, positive after.
  const offsets = SLIDES.map((_, i) => { const o = (((i - active) % n) + n) % n; return o > n / 2 ? o - n : o; });
  const previous = useRef({ offsets });
  // Wrap-around moves are instant, so no card sweeps across the view.
  const jumps = offsets.map((o, i) => Math.abs(o - previous.current.offsets[i]) > 1);
  useEffect(() => { previous.current = { offsets }; });
  useEffect(() => {
    setMounted(true);
    if (!sectionRef.current) return;
    const observer = new IntersectionObserver(([entry]) => setOnScreen(entry.isIntersecting), { threshold: 0.3 });
    observer.observe(sectionRef.current);
    return () => observer.disconnect();
  }, []);
  const go = (step: number) => setActive((a) => (a + step + n) % n);
  const running = !paused && onScreen && !held.hover && !held.focus;

  const swipe = useRef<{ x: number; y: number } | null>(null);
  // Touch and pen only: a mouse drag selects text instead of changing the card.
  const onPointerDown = (event: PointerEvent) => { swipe.current = event.pointerType === 'mouse' ? null : { x: event.clientX, y: event.clientY }; };
  const onPointerUp = (event: PointerEvent) => {
    const start = swipe.current; swipe.current = null;
    if (!start) return;
    const dx = event.clientX - start.x, dy = event.clientY - start.y;
    if (Math.abs(dx) > 48 && Math.abs(dx) > Math.abs(dy) * 1.3) go(dx < 0 ? dir : -dir);
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === 'ArrowRight') { event.preventDefault(); go(dir); }
    if (event.key === 'ArrowLeft') { event.preventDefault(); go(-dir); }
  };
  const link = (id: string, label: string, primary = false) => (
    <a className={primary ? 's-btn s-btn-primary' : 's-btn s-btn-secondary'} href={`#${id}`}>
      {label}{!primary && <ArrowRight className="h-link-arrow" size={15} />}
    </a>
  );
  const name = (i: number) => ({ intro: t('ui.explore'), brand: t('hero.benefit3') } as Record<string, string>)[SLIDES[i]] ?? t(`nav.${SLIDES[i]}`);

  const content = (id: SlideId) => {
    if (id === 'intro') return (
      <>
        <HeroField active={SLIDES[active] === 'intro'} />
        <div ref={gen.ref} className={`h-hero-content ${gen.className}`}>
          <p className="h-hero-eyebrow">{t('hero.eyebrow')}</p>
          <h1 className="s-h1"><Gen text={t('hero.line1')} base={150} /><span className="h-line2"><Gen text={t('hero.line2')} base={150 + words(t('hero.line1')) * HEAD_MS} /></span></h1>
          <p className="h-hero-description"><Gen text={t('hero.description')} base={700} /></p>
          <div className="h-hero-actions">{link('setup', t('ui.explore'), true)}{link('daily', t('nav.daily'))}</div>
          <HeroAsk />
          <span className="h-hero-note">{t('hero.note')}</span>
        </div>
      </>
    );
    if (id === 'brand') return (
      <>
        <DotArt kind="mark" active={SLIDES[active] === 'brand'} />
        <div className="h-hero-content h-brand-content">
          <h2 className="s-h2">{t('shift.title')}</h2>
          <p className="h-hero-description">{t('shift.description')}</p>
          <div className="h-hero-actions">{link('platform', t('nav.platform'))}</div>
          <div className="h-hero-benefits">{[Globe2, ShieldCheck, Layers3].map((Icon, index) => <span key={index}><Icon size={15} />{t(`hero.benefit${index + 1}`)}</span>)}</div>
        </div>
      </>
    );
    return (
      <>
        <DotArt kind={id} active={SLIDES[active] === id} />
        <div className="h-slide-copy"><h2 className="s-h2">{lines(t(`${id}.title`))}</h2><p>{t(`${id}.description`)}</p>{link(id, t(`nav.${id}`))}</div>
        <div className="h-slide-center">{id === 'setup' ? <HeroAsk /> : <span className="h-slide-chip">{id === 'daily' ? <LayoutDashboard size={34} /> : <ShieldCheck size={34} />}</span>}</div>
      </>
    );
  };

  return (
    <section ref={sectionRef} id="hero" className="h-hero" aria-roledescription={t('ui.carousel')} aria-label={t('ui.highlights')} onKeyDown={onKeyDown}
      onFocus={(event) => { if ((event.target as HTMLElement).matches(':focus-visible')) setHeld((h) => ({ ...h, focus: true })); }}
      onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node)) setHeld((h) => ({ ...h, focus: false })); }}>
      <div className="h-viewport" onPointerDown={onPointerDown} onPointerUp={onPointerUp} onPointerCancel={() => { swipe.current = null; }}
        onPointerEnter={(event) => { if (event.pointerType === 'mouse') setHeld((h) => ({ ...h, hover: true })); }} onPointerLeave={() => setHeld((h) => ({ ...h, hover: false }))}>
        <div className="h-track">{SLIDES.map((id, i) => {
          const on = offsets[i] === 0;
          return (
            <article key={id} className={`h-slide h-slide-${id}${on ? ' active' : ''}${jumps[i] ? ' jump' : ''}`} style={{ '--o': offsets[i] } as CSSProperties}
              inert={!on} aria-hidden={on ? undefined : true} role="group" aria-roledescription={t('ui.slide')} aria-label={`${i + 1} / ${n} · ${name(i)}`} data-slide={id}>
              {content(id)}
            </article>
          );
        })}</div>
      </div>
      <div className="h-hero-base">
        <p className="h-slide-status" aria-live={running ? 'off' : 'polite'}>
          <span className="h-slide-count" dir="ltr">{String(active + 1).padStart(2, '0')} / {String(n).padStart(2, '0')}</span>
          {/* The bar fills while the card is shown; when it finishes, the next card comes in. Armed after mount so a server-rendered bar can never stall. */}
          <span className="h-slide-progress" data-running={running}>{mounted && <i key={active} style={{ animationDuration: `${AUTOPLAY_MS}ms` }} onAnimationEnd={() => go(1)} />}</span>
          <span>{name(active)}</span>
        </p>
        <div className="h-carousel-controls">
          <button className="h-motion-toggle" aria-pressed={paused} onClick={toggleMotion}>{paused ? <Play size={13} /> : <Pause size={13} />}<span>{t(paused ? 'ui.resumeMotion' : 'ui.pauseMotion')}</span></button>
          <button className="h-carousel-arrow" aria-label={t('ui.prevSlide')} onClick={() => go(-1)}><ChevronLeft size={18} /></button>
          <button className="h-carousel-arrow" aria-label={t('ui.nextSlide')} onClick={() => go(1)}><ChevronRight size={18} /></button>
        </div>
      </div>
    </section>
  );
}

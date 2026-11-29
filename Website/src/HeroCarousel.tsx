import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent } from 'react';
import { ArrowRight, ChevronLeft, ChevronRight, Globe2, Layers3, LayoutDashboard, Pause, Play, ShieldCheck } from 'lucide-react';
import { t } from './content';
import { usePreferences, type SectionId } from './preferences';
import { Gen, HEAD_MS, useGenerate, words } from './Generated';
import { HeroAsk } from './Visuals';
import { DotArt } from './DotArt';
import { HeroField } from './HeroField';

type SlideId = 'intro' | 'brand' | 'setup' | 'daily' | 'trust';
const SLIDES: SlideId[] = ['intro', 'brand', 'setup', 'daily', 'trust'];
/** Time each card stays before the carousel moves on (also the progress bar's duration). */
export const AUTOPLAY_MS = 7000;
const lines = (text: string) => text.split('\n').flatMap((line, i) => i ? [<br key={i}/>, line] : [line]);

/**
 * Hero carousel: large cards with peeked neighbours. It loops and moves on by itself; the
 * motion control, hover, keyboard focus (not a mouse click), an offscreen hero and reduced motion all hold it. It
 * follows reading direction (in Arabic the next card sits on the left).
 */
export function HeroCarousel({ navigate }: { navigate: (id: SectionId) => void }) {
  const locale = usePreferences(s => s.locale);
  const paused = usePreferences(s => s.motionPaused);
  const gen = useGenerate<HTMLDivElement>(2000);
  const [active, setActive] = useState(0);
  const [held, setHeld] = useState({ hover: false, focus: false });
  const [onScreen, setOnScreen] = useState(true);
  const sectionRef = useRef<HTMLElement>(null);
  const n = SLIDES.length, dir = locale === 'ar' ? -1 : 1;
  // Position relative to the active card: negative before, 0 active, positive after.
  const offsets = SLIDES.map((_, i) => { const o = ((i - active) % n + n) % n; return o > n / 2 ? o - n : o; });
  const previous = useRef({ offsets, dir });
  // Wrap-around moves and a reading-direction switch are instant, so no card sweeps across the view.
  const jumps = offsets.map((o, i) => previous.current.dir !== dir || Math.abs(o - previous.current.offsets[i]) > 1);
  useEffect(() => { previous.current = { offsets, dir }; });
  useEffect(() => {
    if (!sectionRef.current) return;
    const observer = new IntersectionObserver(([entry]) => setOnScreen(entry.isIntersecting), { threshold: .3 });
    observer.observe(sectionRef.current);
    return () => observer.disconnect();
  }, []);
  const go = (step: number) => setActive(a => (a + step + n) % n);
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
  const link = (id: SectionId, label: string, primary = false) =>
    <a className={primary ? 'primary-button' : 'secondary-button'} href={`#${id}`} onClick={event => { event.preventDefault(); navigate(id); }}>{label}{!primary && <ArrowRight className="slide-link-arrow" size={15}/>}</a>;
  const name = (i: number) => ({ intro: t(locale, 'ui.explore'), brand: t(locale, 'hero.benefit3') } as Record<string, string>)[SLIDES[i]] ?? t(locale, `nav.${SLIDES[i]}`);

  const content = (id: SlideId) => {
    if (id === 'intro') return <>
      <HeroField active={SLIDES[active] === 'intro'}/>
      <div ref={gen.ref} className={`hero-content ${gen.className}`}><p className="hero-eyebrow">{t(locale, 'hero.eyebrow')}</p><h1 tabIndex={-1}><Gen text={t(locale, 'hero.line1')} base={150}/><span className="hero-line2"><Gen text={t(locale, 'hero.line2')} base={150 + words(t(locale, 'hero.line1')) * HEAD_MS}/></span></h1><p className="hero-description"><Gen text={t(locale, 'hero.description')} base={700}/></p><div className="hero-actions">{link('setup', t(locale, 'ui.explore'), true)}{link('daily', t(locale, 'nav.daily'))}</div><HeroAsk/><span className="hero-note">{t(locale, 'hero.note')}</span></div>
    </>;
    if (id === 'brand') return <>
      <DotArt kind="mark" active={SLIDES[active] === 'brand'}/>
      <div className="hero-content brand-content"><h2>{t(locale, 'shift.title')}</h2><p className="hero-description">{t(locale, 'shift.description')}</p><div className="hero-actions">{link('platform', t(locale, 'nav.platform'))}</div>
        <div className="hero-benefits">{[Globe2, ShieldCheck, Layers3].map((Icon, index) => <span key={index}><Icon size={15}/>{t(locale, `hero.benefit${index + 1}`)}</span>)}</div></div>
    </>;
    return <>
      <DotArt kind={id} active={SLIDES[active] === id}/>
      <div className="slide-copy"><h2>{lines(t(locale, `${id}.title`))}</h2><p>{t(locale, `${id}.description`)}</p>{link(id, t(locale, `nav.${id}`))}</div>
      <div className="slide-center">{id === 'setup' ? <HeroAsk/> : <span className="slide-chip">{id === 'daily' ? <LayoutDashboard size={34}/> : <ShieldCheck size={34}/>}</span>}</div>
    </>;
  };

  return <section ref={sectionRef} id="hero" className="hero-section" aria-roledescription={t(locale, 'ui.carousel')} aria-label={t(locale, 'ui.highlights')} onKeyDown={onKeyDown}
    onFocus={event => { if ((event.target as HTMLElement).matches(':focus-visible')) setHeld(h => ({ ...h, focus: true })); }} onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget as Node)) setHeld(h => ({ ...h, focus: false })); }}>
    <div className="hero-viewport" onPointerDown={onPointerDown} onPointerUp={onPointerUp} onPointerCancel={() => { swipe.current = null; }}
      onPointerEnter={event => { if (event.pointerType === 'mouse') setHeld(h => ({ ...h, hover: true })); }} onPointerLeave={() => setHeld(h => ({ ...h, hover: false }))}>
      <div className="hero-track">{SLIDES.map((id, i) => {
        const on = offsets[i] === 0;
        return <article key={id} className={`hero-slide slide-${id}${on ? ' active' : ''}${jumps[i] ? ' jump' : ''}`} style={{ '--o': offsets[i] * dir } as CSSProperties}
          inert={!on} aria-hidden={on ? undefined : true} role="group" aria-roledescription={t(locale, 'ui.slide')} aria-label={`${i + 1} / ${n} · ${name(i)}`} data-slide={id}>
          {content(id)}
        </article>;
      })}</div>
    </div>
    <div className="hero-base">
      <p className="slide-status" aria-live={running ? 'off' : 'polite'}>
        <span className="slide-count" dir="ltr">{String(active + 1).padStart(2, '0')} / {String(n).padStart(2, '0')}</span>
        {/* The bar fills while the card is shown; when it finishes, the next card comes in. */}
        <span className="slide-progress" data-running={running}><i key={`${active}-${locale}`} style={{ animationDuration: `${AUTOPLAY_MS}ms` }} onAnimationEnd={() => go(1)}/></span>
        <span>{name(active)}</span>
      </p>
      <div className="carousel-controls">
        <button className="motion-toggle" aria-pressed={paused} onClick={() => usePreferences.getState().toggleMotion()}>{paused ? <Play size={13}/> : <Pause size={13}/>}<span>{t(locale, paused ? 'ui.resumeMotion' : 'ui.pauseMotion')}</span></button>
        <button className="carousel-arrow" aria-label={t(locale, 'ui.prevSlide')} onClick={() => go(-1)}><ChevronLeft size={18}/></button>
        <button className="carousel-arrow" aria-label={t(locale, 'ui.nextSlide')} onClick={() => go(1)}><ChevronRight size={18}/></button>
      </div>
    </div>
  </section>;
}

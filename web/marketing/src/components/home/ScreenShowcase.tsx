'use client';

import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { ArrowUp, Check, Layers3, LoaderCircle, RotateCcw } from 'lucide-react';
import { DAILY_SCENES, SETUP_SCENES } from '../../site/home';
import { AppScreen } from './AppScreen';
import { ChapterBridge, ChapterTag } from './Chapters';
import { Gen, words } from './Gen';
import { useHome, useT } from './HomeContext';
import { reducedMotion, useGenerate } from './hooks';
import { Mark } from './Mark';

type Phase = 'idle' | 'typing' | 'building' | 'ready';

/**
 * Intent stories over live product screens: the request types into an Ask Seshna composer, is sent, then the screen
 * assembles block by block and the key block is highlighted. Scripted, not a live model. The server render (and reduced
 * motion) shows every story finished; with motion allowed it is armed after mount and starts on entering view.
 */
export function ScreenShowcase({ kind }: { kind: 'setup' | 'daily' }) {
  const t = useT();
  const { copy } = useHome();
  const ids: readonly string[] = kind === 'setup' ? SETUP_SCENES : DAILY_SCENES;
  const scenes = copy.screens[kind];
  const [selected, setSelected] = useState(ids[0]);
  const [run, setRun] = useState(0);
  const [phase, setPhase] = useState<Phase>('ready');
  const [typed, setTyped] = useState('');
  const [shown, setShown] = useState(99);
  const sectionRef = useRef<HTMLElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const [zoom, setZoom] = useState<CSSProperties>({});
  const scene = scenes[selected];
  const count = scene.blocks.length;

  // Motion allowed: arm after mount (blank screen), start the first story when the section scrolls into view.
  useEffect(() => {
    if (reducedMotion()) return;
    setPhase('idle'); setShown(0);
    const observer = new IntersectionObserver(([entry]) => { if (entry.isIntersecting) { setRun((v) => v || 1); observer.disconnect(); } }, { threshold: 0.35 });
    if (sectionRef.current) observer.observe(sectionRef.current);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!run) return;
    const timers: number[] = [];
    const at = (ms: number, fn: () => void) => timers.push(window.setTimeout(fn, ms));
    setPhase('typing'); setTyped(''); setShown(0);
    const chars = Array.from(scene.prompt);
    const step = Math.max(18, Math.min(34, 1500 / chars.length));
    chars.forEach((_, i) => at(260 + i * step, () => setTyped(chars.slice(0, i + 1).join(''))));
    const sent = 260 + chars.length * step + 380;
    at(sent, () => { setPhase('building'); setTyped(''); });
    scene.blocks.forEach((_, i) => at(sent + 420 + i * 430, () => setShown(i + 1)));
    at(sent + 420 + count * 430 + 250, () => setPhase('ready'));
    return () => timers.forEach(clearTimeout);
  }, [run, selected]);

  // Phones: once the screen is ready, zoom on the highlighted block (CSS applies it only at narrow widths).
  useEffect(() => {
    const stage = stageRef.current;
    const lit = stage?.querySelector<HTMLElement>('[data-highlight]');
    if (!stage || !lit) return;
    const measure = () => {
      let x = 0, y = 0, el: HTMLElement | null = lit;
      while (el && el !== stage) { x += el.offsetLeft; y += el.offsetTop; el = el.offsetParent as HTMLElement | null; }
      const w = (lit.offsetWidth / stage.offsetWidth) * 100, h = (lit.offsetHeight / stage.offsetHeight) * 100;
      const cx = (x / stage.offsetWidth) * 100 + w / 2, cy = (y / stage.offsetHeight) * 100 + h / 2;
      const scale = Math.max(1, Math.min(2.4, 88 / w, 78 / h));
      const pan = (c: number) => Math.min(0, Math.max(100 - 100 * scale, 50 - scale * c));
      setZoom({ '--zx': `${pan(cx)}%`, '--zy': `${pan(cy)}%`, '--zs': scale } as CSSProperties);
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(stage);
    return () => observer.disconnect();
  }, [selected]);

  const title = t(`${kind}.title`), description = t(`${kind}.description`);
  const heading = useGenerate<HTMLDivElement>(words(title) * 40 + words(description) * 22 + 500);
  const frameRef = useRef<HTMLDivElement>(null);
  const choose = (id: string) => { setSelected(id); setRun((v) => v + 1); };
  /** Clicking a story on a wide screen brings the whole product screen into view under the sticky header. */
  const chooseAndShow = (id: string) => {
    choose(id);
    const frame = frameRef.current;
    if (!frame || !window.matchMedia('(min-width: 961px)').matches) return;
    const bar = window.matchMedia('(min-width: 851px)').matches ? 52 : 0; // chapter bar under the header (3.25rem)
    const header = (parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--site-header-h')) * 16 || 72) + bar;
    const r = frame.getBoundingClientRect();
    if (r.top >= header && r.bottom <= window.innerHeight) return;
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    window.scrollTo({ top: window.scrollY + r.top - header - 12, behavior: reduce ? 'auto' : 'smooth' });
  };
  const ready = phase === 'ready';
  const building = phase === 'building' || ready;

  return (
    <section ref={sectionRef} id={kind} className={`h-section h-showcase ${kind}`}>
      <div className="s-container">
        <div ref={heading.ref} className={`h-heading ${heading.className}`}>
          <ChapterTag id={kind} /><h2 className="s-h2"><Gen text={title} /></h2><p><Gen text={description} base={words(title) * 40} /></p>
        </div>
        <div className="h-showcase-composition">
          <div className="h-intent-column">
            <div className="h-intent-stories" role="group" aria-label={title.replace('\n', ' ')}>{ids.map((id) => {
              const s = scenes[id], active = id === selected;
              return (
                <button className={`h-intent-story ${active ? 'selected' : ''}`} key={id} aria-pressed={active} data-intent={id} onClick={() => chooseAndShow(id)}>
                  <div className="h-intent-label"><span>{s.label}</span><span className="h-intent-badge">{active ? <><span className={ready ? 'h-ready-dot' : 'composing-dot'} />{t(ready ? 'ui.generated' : 'ui.generating')}</> : <><Layers3 size={12} />{t('ui.chooseIntent')}</>}</span></div>
                  <h3>“{s.prompt}”</h3><p>{s.description}</p>
                </button>
              );
            })}</div>
            {/* Phones and tablets: the choices are compact chips; the chosen request is spelled out once here. */}
            <div className="h-intent-detail" key={selected}><b>“{scene.prompt}”</b><span>{scene.description}</span></div>
          </div>
          <div ref={frameRef} className="h-screen-frame" data-phase={phase} data-active-intent={selected}>
            <div className="h-frame-bar"><span className="h-frame-dots" aria-hidden="true"><i /><i /><i /></span><span className="h-frame-status" role="status" aria-live="polite">{ready ? <Check size={12} /> : <LoaderCircle className="h-spin" size={12} />}{t(ready ? 'ui.screenReady' : 'ui.building')}</span></div>
            <div className="h-screen-stage" ref={stageRef}>
              <div className="h-screen-zoom" data-ready={ready} style={zoom}>
                <AppScreen scene={scene} shown={shown} ready={ready} />
                <div className={`h-veil ${shown > 0 || ready ? 'gone' : ''}`} aria-hidden="true">{!building && <div className="h-veil-skeleton"><span /><span /><span /></div>}</div>
              </div>
            </div>
            <form className="h-composer" onSubmit={(event) => { event.preventDefault(); choose(selected); }}>
              <span className="h-composer-mark"><Mark size={16} /></span>
              <div className="h-composer-text" aria-hidden="true">{phase === 'typing' ? <bdi>{typed}<span className="h-caret" /></bdi> : <span className="h-composer-placeholder">{t('ui.askPlaceholder')}</span>}</div>
              <span className="h-sr-only">{scene.prompt}</span>
              <button type="submit" className={`h-send ${phase === 'typing' && typed === scene.prompt ? 'armed' : ''}`} aria-label={t('ui.replay')}><ArrowUp size={15} /></button>
            </form>
            <div className="h-frame-footer"><span>{t('ui.realScreen')}</span><button aria-label={t('ui.replay')} onClick={() => choose(selected)}><RotateCcw size={15} /></button></div>
          </div>
        </div>
        <ChapterBridge id={kind} />
      </div>
    </section>
  );
}

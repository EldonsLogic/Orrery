import { useEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import { useMedia } from './useMedia';
import { ArrowUp, Check, Layers3, LoaderCircle, RotateCcw } from 'lucide-react';
import { t } from './content';
import { usePreferences } from './preferences';
import { CONTENT_AREA, place, screenSrc, type Region, type ScreenScene } from './screens';
import { Gen, GenTag, useGenerate, words } from './Generated';
import { Mark } from './Mark';

type Phase = 'idle' | 'typing' | 'building' | 'ready';

const clip = (r: Region) => `inset(${r.y}% ${100 - r.x - r.w}% ${100 - r.y - r.h}% ${r.x}% round 10px)`;
const box = (r: Region): CSSProperties => ({ left: `${r.x}%`, top: `${r.y}%`, width: `${r.w}%`, height: `${r.h}%` }); // rtl-ok: capture coordinates are physical

/**
 * a2ui-style intent stories over real product captures: the request types into an Ask Seshna
 * composer, is sent, then the real screen assembles region by region. Scripted, not a live model.
 */
export function ScreenShowcase({ kind, scenes }: { kind: 'setup' | 'daily'; scenes: ScreenScene[] }) {
  const locale = usePreferences(s => s.locale);
  const theme = usePreferences(s => s.theme);
  const [selected, setSelected] = useState(scenes[0].id);
  const [run, setRun] = useState(0);
  const [phase, setPhase] = useState<Phase>('idle');
  const [typed, setTyped] = useState('');
  const [shown, setShown] = useState(0);
  const [loaded, setLoaded] = useState(false);
  const sectionRef = useRef<HTMLElement>(null);
  const finished = useRef('');
  const scene = scenes.find(s => s.id === selected)!;
  const copy = scene.copy[locale];
  const rtl = locale === 'ar';
  const src = screenSrc(scene.image, locale, theme);
  const layout = (rtl && scene.ar) || scene;

  // Start the first story when the section scrolls into view.
  useEffect(() => {
    const observer = new IntersectionObserver(([entry]) => { if (entry.isIntersecting) { setRun(v => v || 1); observer.disconnect(); } }, { threshold: .35 });
    if (sectionRef.current) observer.observe(sectionRef.current);
    return () => observer.disconnect();
  }, []);

  // Preload every capture for the current language and theme so switching stories never flashes.
  useEffect(() => { scenes.forEach(s => { const img = new Image(); img.src = screenSrc(s.image, locale, theme); }); }, [locale, theme, scenes]);

  useEffect(() => {
    if (!run) return;
    // A language switch after the story finished just swaps the capture; it does not replay.
    const key = `${run}-${selected}`;
    if (finished.current === key) { setTyped(''); setShown(layout.regions.length); setPhase('ready'); return; }
    const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduced) { finished.current = key; setTyped(''); setShown(layout.regions.length); setPhase('ready'); return; }
    const timers: number[] = [];
    const at = (ms: number, fn: () => void) => timers.push(window.setTimeout(fn, ms));
    setPhase('typing'); setTyped(''); setShown(0);
    const step = Math.max(18, Math.min(34, 1500 / copy.prompt.length));
    const chars = Array.from(copy.prompt);
    chars.forEach((_, i) => at(260 + i * step, () => setTyped(chars.slice(0, i + 1).join(''))));
    const sent = 260 + chars.length * step + 380;
    at(sent, () => { setPhase('building'); setTyped(''); });
    layout.regions.forEach((_, i) => at(sent + 420 + i * 430, () => setShown(i + 1)));
    at(sent + 420 + layout.regions.length * 430 + 250, () => { finished.current = key; setPhase('ready'); });
    return () => timers.forEach(clearTimeout);
  }, [run, selected, locale]); // eslint-disable-line react-hooks/exhaustive-deps

  const title = t(locale, `${kind}.title`), description = t(locale, `${kind}.description`);
  const gen = useGenerate<HTMLDivElement>(words(title) * 40 + words(description) * 22 + 500);
  const choose = (id: string) => { setSelected(id); setRun(v => v + 1); };
  const ready = phase === 'ready';
  // Phones: once the screen is ready, zoom in on the highlighted area so it is readable.
  const phone = useMedia('(max-width: 640px)');
  const zoom = useMemo<CSSProperties | undefined>(() => {
    if (!phone || !ready) return undefined;
    const h = place(layout.highlight, rtl);
    const scale = Math.max(1, Math.min(2.4, 88 / h.w, 78 / h.h));
    const pan = (center: number) => Math.min(0, Math.max(100 - 100 * scale, 50 - scale * center));
    return { transform: `translate(${pan(h.x + h.w / 2)}%, ${pan(h.y + h.h / 2)}%) scale(${scale})` };
  }, [phone, ready, layout, rtl]);
  const building = phase === 'building' || ready;

  return <section ref={sectionRef} id={kind} className={`showcase-section ${kind} screen-showcase`}>
    <div className="section-container">
      <div ref={gen.ref} className={`section-heading ${gen.className}`}><GenTag index={kind === 'setup' ? 2 : 3}/><h2 tabIndex={-1}><Gen text={title}/></h2><p><Gen text={description} base={words(title) * 40}/></p></div>
      <div className="showcase-composition">
        <div className="intent-column"><div className="intent-stories" role="group" aria-label={title.replace('\n', ' ')}>{scenes.map(s => {
          const active = s.id === selected;
          return <button className={`intent-story ${active ? 'selected' : ''}`} key={s.id} aria-pressed={active} data-intent={s.id} onClick={() => choose(s.id)}>
            <div className="intent-label"><span>{s.copy[locale].label}</span><span className="intent-badge">{active ? <><span className={ready ? 'ready-dot' : 'composing-dot'}/>{t(locale, ready ? 'ui.generated' : 'ui.generating')}</> : <><Layers3 size={11}/>{t(locale, 'ui.chooseIntent')}</>}</span></div>
            <h3>“{s.copy[locale].prompt}”</h3><p>{s.copy[locale].description}</p>
          </button>;
        })}</div>
        {/* Phones and tablets: the choices are compact chips; the chosen request is spelled out once here. */}
        <div className="intent-detail" key={`${selected}-${locale}`}><b>“{copy.prompt}”</b><span>{copy.description}</span></div></div>
        <div className="screen-frame" data-phase={phase} data-active-intent={selected}>
          <div className="screen-frame-bar"><span className="frame-dots" aria-hidden="true"><i/><i/><i/></span><span className="screen-frame-status" role="status" aria-live="polite">{ready ? <Check size={12}/> : <LoaderCircle className="loading-icon" size={12}/>}{t(locale, ready ? 'ui.screenReady' : 'ui.building')}</span></div>
          <div className="screen-stage"><div className="screen-zoom" style={zoom}>
            <img className={`screen-base ${loaded ? '' : 'loading'}`} src={src} alt={`${t(locale, 'ui.realScreen')}: ${copy.description}`} width="2160" height="1350" onLoad={() => setLoaded(true)} decoding="async"/>
            <div className={`screen-veil ${ready ? 'gone' : ''}`} style={box(place(CONTENT_AREA, rtl))} aria-hidden="true">{!building && <div className="veil-skeleton"><span/><span/><span/></div>}</div>
            {layout.regions.map((region, i) => <div key={`${selected}-${locale}-${theme}-${run}-${i}`} className={`screen-tile ${i < shown ? 'in' : ''}`} style={{ backgroundImage: `url(${src})`, clipPath: clip(place(region, rtl)) }} aria-hidden="true"/>)}
            <div className={`screen-highlight ${ready ? 'on' : ''}`} style={box(place(layout.highlight, rtl))} aria-hidden="true"/>
          </div></div>
          <form className="screen-composer" onSubmit={event => { event.preventDefault(); choose(selected); }}>
            <span className="composer-mark"><Mark size={16}/></span>
            <div className="composer-text" aria-hidden="true">{phase === 'typing' ? <bdi>{typed}<span className="caret"/></bdi> : <span className="composer-placeholder">{t(locale, 'ui.askPlaceholder')}</span>}</div>
            <span className="sr-only">{copy.prompt}</span>
            <button type="submit" className={`composer-send ${phase === 'typing' && typed === copy.prompt ? 'armed' : ''}`} aria-label={t(locale, 'ui.replay')}><ArrowUp size={15}/></button>
          </form>
          <div className="product-frame-footer"><span>{t(locale, 'ui.realScreen')}</span><button aria-label={t(locale, 'ui.replay')} onClick={() => choose(selected)}><RotateCcw size={15}/></button></div>
        </div>
      </div>
    </div>
  </section>;
}

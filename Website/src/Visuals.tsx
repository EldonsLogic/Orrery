import { useEffect, useRef, useState, type CSSProperties, type RefObject } from 'react';
import { ArrowRight, ArrowUp, Check, FileText, Lock, ScrollText, Sparkles, UserCheck } from 'lucide-react';
import { t } from './content';
import { usePreferences } from './preferences';
import { Mark } from './Mark';

const reducedMotion = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

/** True while the element is on screen. */
function useOnScreen(ref: RefObject<HTMLElement | null>, margin = '0px') {
  const [on, setOn] = useState(false);
  useEffect(() => {
    if (!ref.current) return;
    const observer = new IntersectionObserver(([entry]) => setOn(entry.isIntersecting), { rootMargin: margin });
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [ref, margin]);
  return on;
}

/**
 * Advances a counter every `ms` while the visual is on screen and motion is allowed. Loops stop
 * with the page's "Pause background" control, offscreen, and under reduced motion.
 */
function useLoop(ref: RefObject<HTMLElement | null>, ms: number, length: number) {
  const paused = usePreferences(s => s.motionPaused);
  const on = useOnScreen(ref);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!on || paused || reducedMotion()) return;
    const timer = window.setInterval(() => setTick(v => (v + 1) % length), ms);
    return () => clearInterval(timer);
  }, [on, paused, ms, length]);
  return { tick, running: on && !paused };
}

/** Hero: an Ask Seshna line that types example requests and answers each with a result chip. */
export function HeroAsk() {
  const locale = usePreferences(s => s.locale);
  const ref = useRef<HTMLDivElement>(null);
  const { tick } = useLoop(ref, 4200, 4);
  const n = tick + 1;
  const prompt = t(locale, `hero.ask.p${n}`), result = t(locale, `hero.ask.r${n}`);
  const [typed, setTyped] = useState(prompt);
  const [answered, setAnswered] = useState(true);
  useEffect(() => {
    if (reducedMotion()) { setTyped(prompt); setAnswered(true); return; }
    const chars = Array.from(prompt);
    const timers = chars.map((_, i) => window.setTimeout(() => setTyped(chars.slice(0, i + 1).join('')), 200 + i * 32));
    setTyped(''); setAnswered(false);
    timers.push(window.setTimeout(() => setAnswered(true), 200 + chars.length * 32 + 450));
    return () => timers.forEach(clearTimeout);
  }, [prompt]);
  return <div ref={ref} className="hero-ask" aria-hidden="true">
    <div className="hero-ask-bar"><Mark size={16}/><span className="hero-ask-label">{t(locale, 'hero.ask.label')}</span><bdi dir="auto" className="hero-ask-text">{typed}{!answered && <span className="caret"/>}</bdi><span className={`composer-send ${answered ? '' : 'armed'}`}><ArrowUp size={14}/></span></div>
    <div className={`hero-ask-result ${answered ? 'in' : ''}`} key={n}><Sparkles size={13}/><span>{result}</span></div>
  </div>;
}

/**
 * Problem: each tool a business patches together today, what it costs, and the one thing it
 * becomes in Seshna. Rows resolve one by one; a pulse then keeps travelling along each link.
 */
export function ConvergeVisual({ play }: { play: boolean }) {
  const locale = usePreferences(s => s.locale);
  const ref = useRef<HTMLDivElement>(null);
  const paused = usePreferences(s => s.motionPaused);
  const on = useOnScreen(ref);
  return <div ref={ref} className={`converge ${play ? 'play' : ''} ${on && !paused ? 'flow' : ''}`} aria-hidden="true">
    <div className="converge-head"><span>{t(locale, 'visual.before')}</span><span/><span><Mark size={14}/>{t(locale, 'visual.after')}</span></div>
    <ol className="converge-rows">{[1, 2, 3, 4].map((i, n) => <li key={i} className="pair" style={{ '--n': n } as CSSProperties}>
      <div className="pair-before"><b>{t(locale, `visual.tool${i}`)}</b><small>{t(locale, `visual.cost${i}`)}</small></div>
      <div className="pair-link"><span className="pair-line"><i/></span><ArrowRight className="pair-arrow" size={14}/></div>
      <div className="pair-after"><Check size={14}/><span>{t(locale, `visual.fix${i}`)}</span></div>
    </li>)}</ol>
    <div className="converge-foot"><span className="converge-foot-line"/><span>{t(locale, 'visual.one')}</span><span className="converge-foot-line"/></div>
  </div>;
}

/** Trust: a purchase order travels from AI draft, to fixed-rule maths, to a person, to the audit trail. */
export function TrustPipeline() {
  const locale = usePreferences(s => s.locale);
  const ref = useRef<HTMLDivElement>(null);
  const { tick } = useLoop(ref, 1600, 5);
  const stage = reducedMotion() ? 4 : tick; // 0..3 active stage, 4 = all done (pause before the loop)
  const icons = [FileText, Lock, UserCheck, ScrollText];
  return <div ref={ref} className="pipeline" data-stage={stage} aria-hidden="true">
    <span className="pipeline-caption">{t(locale, 'pipe.title')}</span>
    <ol className="pipeline-steps">{[1, 2, 3, 4].map((n, i) => {
      const Icon = icons[i];
      const state = stage > i || stage === 4 ? 'done' : stage === i ? 'active' : 'waiting';
      return <li key={n} className={`pipe-step ${state}`}>
        <div className="pipe-head"><span className="pipe-icon"><Icon size={16}/></span><div><b>{t(locale, `pipe.s${n}`)}</b><small>{t(locale, `pipe.s${n}d`)}</small></div></div>
        <div className="pipe-body">
          {n === 1 && <div className="pipe-draft"><span/><span/><span/></div>}
          {n === 2 && <dl className="pipe-math"><div><dt>{t(locale, 'pipe.subtotal')}</dt><dd dir="ltr">10,500.00</dd></div><div><dt>{t(locale, 'pipe.vat')}</dt><dd dir="ltr">1,575.00</dd></div><div><dt>{t(locale, 'pipe.total')}</dt><dd dir="ltr">12,075.00</dd></div></dl>}
          {n === 3 && <span className="pipe-approve">{state === 'done' ? <><Check size={13}/>{t(locale, 'pipe.approved')}</> : t(locale, 'pipe.approve')}</span>}
          {n === 4 && <span className="pipe-log"><Check size={12}/>{t(locale, 'pipe.log')}</span>}
        </div>
      </li>;
    })}</ol>
  </div>;
}

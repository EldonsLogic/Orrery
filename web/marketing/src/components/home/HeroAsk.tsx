'use client';

import { useEffect, useRef, useState } from 'react';
import { ArrowUp, Sparkles } from 'lucide-react';
import { useT } from './HomeContext';
import { reducedMotion, useLoop } from './hooks';
import { Mark } from './Mark';

/** An Ask Seshna line that types example requests and answers each with a result chip. Decorative; the text is in the DOM. */
export function HeroAsk() {
  const t = useT();
  const ref = useRef<HTMLDivElement>(null);
  const { tick, running } = useLoop(ref, 4200, 4);
  const n = tick + 1;
  const prompt = t(`hero.ask.p${n}`), result = t(`hero.ask.r${n}`);
  const [typed, setTyped] = useState(prompt);
  const [answered, setAnswered] = useState(true);
  const first = useRef(true);
  useEffect(() => {
    // The first request stays fully shown until the loop moves on (server render and first paint match).
    if (first.current) { first.current = false; return; }
    if (reducedMotion() || !running) { setTyped(prompt); setAnswered(true); return; }
    const chars = Array.from(prompt);
    const timers = chars.map((_, i) => window.setTimeout(() => setTyped(chars.slice(0, i + 1).join('')), 200 + i * 32));
    setTyped(''); setAnswered(false);
    timers.push(window.setTimeout(() => setAnswered(true), 200 + chars.length * 32 + 450));
    return () => timers.forEach(clearTimeout);
  }, [prompt]);
  return (
    <div ref={ref} className="h-ask" aria-hidden="true">
      <div className="h-ask-bar">
        <Mark size={16} />
        <span className="h-ask-label">{t('hero.ask.label')}</span>
        <bdi dir="auto" className="h-ask-text">{typed}{!answered && <span className="h-caret" />}</bdi>
        <span className={`h-send ${answered ? '' : 'armed'}`}><ArrowUp size={14} /></span>
      </div>
      <div className={`h-ask-result ${answered ? 'in' : ''}`} key={n}><Sparkles size={13} /><span>{result}</span></div>
    </div>
  );
}

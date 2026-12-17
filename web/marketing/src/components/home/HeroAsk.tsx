'use client';

import { useEffect, useState } from 'react';
import { ArrowUp, Sparkles } from 'lucide-react';
import { useHome, useT } from './HomeContext';
import { reducedMotion } from './hooks';
import { Mark } from './Mark';

/**
 * A sample Ask Seshna exchange: one request and its reply. The server render, reduced motion and the paused state show
 * it finished; otherwise it types once when its slide arrives and rests on the finished state. Sample data.
 */
export function HeroAsk({ prompt, result, active }: { prompt: string; result: string; active: boolean }) {
  const t = useT();
  const { paused } = useHome();
  const [typed, setTyped] = useState(prompt);
  const [answered, setAnswered] = useState(true);
  useEffect(() => {
    if (!active || reducedMotion() || paused) return;
    const chars = Array.from(prompt);
    const timers = chars.map((_, i) => window.setTimeout(() => setTyped(chars.slice(0, i + 1).join('')), 400 + i * 28));
    setTyped(''); setAnswered(false);
    timers.push(window.setTimeout(() => setAnswered(true), 400 + chars.length * 28 + 400));
    return () => { timers.forEach(clearTimeout); setTyped(prompt); setAnswered(true); };
  }, [prompt, active, paused]);
  return (
    <div className="h-ask" aria-hidden="true">
      <div className="h-ask-bar">
        <Mark size={16} />
        <span className="h-ask-label">{t('hero.ask.label')}</span>
        <bdi dir="auto" className="h-ask-text">{typed}{!answered && <span className="h-caret" />}</bdi>
        <span className={`h-send ${answered ? '' : 'armed'}`}><ArrowUp size={14} /></span>
      </div>
      <div className={`h-ask-result ${answered ? 'in' : ''}`}><Sparkles size={13} /><span>{result}</span></div>
    </div>
  );
}

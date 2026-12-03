'use client';

import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { ArrowRight, Check } from 'lucide-react';
import { useHome, useT } from './HomeContext';
import { reducedMotion, useOnScreen } from './hooks';
import { Mark } from './Mark';

/**
 * Problem: each tool a business patches together today, what it costs, and the one thing it becomes in Seshna. Rows
 * resolve one by one; a pulse then keeps travelling along each link. The server render shows the finished picture;
 * after mount (motion allowed) it is armed, then plays when it scrolls into view.
 */
export function ConvergeVisual() {
  const t = useT();
  const { paused } = useHome();
  const ref = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<'static' | 'armed' | 'play'>('static');
  const on = useOnScreen(ref);
  useEffect(() => {
    const el = ref.current;
    if (!el || reducedMotion()) return;
    const top = el.getBoundingClientRect().top;
    if (top < innerHeight * 0.7) { setState('play'); return; }
    setState('armed');
    const observer = new IntersectionObserver(([entry]) => { if (entry.isIntersecting) { setState('play'); observer.disconnect(); } }, { threshold: 0.25 });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  return (
    <div ref={ref} className={`h-converge ${state} ${on && !paused ? 'flow' : ''}`} aria-hidden="true">
      <div className="h-converge-head"><span>{t('visual.before')}</span><span /><span><Mark size={14} />{t('visual.after')}</span></div>
      <ol className="h-converge-rows">{[1, 2, 3, 4].map((i, n) => (
        <li key={i} className="h-pair" style={{ '--n': n } as CSSProperties}>
          <div className="h-pair-before"><b>{t(`visual.tool${i}`)}</b><small>{t(`visual.cost${i}`)}</small></div>
          <div className="h-pair-link"><span className="h-pair-line"><i /></span><ArrowRight className="h-pair-arrow" size={14} /></div>
          <div className="h-pair-after"><Check size={14} /><span>{t(`visual.fix${i}`)}</span></div>
        </li>
      ))}</ol>
      <div className="h-converge-foot"><span className="h-converge-foot-line" /><span>{t('visual.one')}</span><span className="h-converge-foot-line" /></div>
    </div>
  );
}

'use client';

import { useEffect, useRef, useState } from 'react';
import { Check, LoaderCircle } from 'lucide-react';
import { BlockView } from './blocks';
import { useHome, useT } from './HomeContext';
import { reducedMotion } from './hooks';
import { Mark } from './Mark';

/**
 * Generated-looking view for one module: the request types into the bar, then the view composes block by block.
 * Scripted sample content from content/home, not a live model. The server render (and reduced motion) shows the
 * finished view; with motion allowed it is armed after mount and composes when it scrolls into view.
 */
export function ModuleVisual({ id }: { id: string }) {
  const t = useT();
  const { copy } = useHome();
  const spec = copy.visuals[id];
  const prompt = spec.prompt;
  const ref = useRef<HTMLDivElement>(null);
  const [armed, setArmed] = useState(false);
  const [seen, setSeen] = useState(false);
  const [typed, setTyped] = useState('');
  const [shown, setShown] = useState(0);
  useEffect(() => { if (!reducedMotion()) setArmed(true); }, []);
  // The first view composes when it scrolls into view, not off-screen at page load.
  useEffect(() => {
    if (!armed || seen || !ref.current) return;
    const observer = new IntersectionObserver(([entry]) => { if (entry.isIntersecting) { setSeen(true); observer.disconnect(); } }, { rootMargin: '0px 0px -15% 0px' });
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [armed, seen]);
  useEffect(() => {
    if (!armed) return;
    setTyped(''); setShown(0);
    if (!seen) return;
    const chars = Array.from(prompt), step = Math.max(12, Math.min(24, 700 / chars.length));
    const timers = chars.map((_, i) => window.setTimeout(() => setTyped(chars.slice(0, i + 1).join('')), 80 + i * step));
    const sent = 80 + chars.length * step + 200;
    spec.blocks.forEach((_, i) => timers.push(window.setTimeout(() => setShown(i + 1), sent + 150 + i * 380)));
    return () => timers.forEach(clearTimeout);
  }, [armed, seen, id, prompt, spec]);
  const text = armed ? typed : prompt;
  const count = armed ? shown : spec.blocks.length;
  const ready = count >= spec.blocks.length;
  return (
    <div ref={ref} className="h-module-visual" data-module={id} data-ready={ready} aria-hidden="true">
      <div className="h-mv-top"><span className="h-mv-status">{ready ? <Check size={11} /> : <LoaderCircle className="h-spin" size={11} />}<bdi>Seshna</bdi>&nbsp;·&nbsp;{t(ready ? 'ui.generated' : 'ui.generating')}</span><span>{t('visual.sample')}</span></div>
      <div className="h-mv-ask"><Mark size={14} /><bdi dir="auto">{text}{text !== prompt ? <span className="h-caret" /> : null}</bdi></div>
      <h4 className="h-mv-title">{t(`module.${id}.title`)}</h4>
      <div className="h-mv-blocks">{spec.blocks.map((block, i) => (
        <div key={`${id}-${i}`} className={`h-mv-block ${i < count ? 'in' : ''}`}>{i < count ? <BlockView block={block} /> : <div className="h-skeleton"><span /><span /></div>}</div>
      ))}</div>
    </div>
  );
}

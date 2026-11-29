import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { ArrowRight, Check, Circle, Clock3, LoaderCircle } from 'lucide-react';
import { t, type Locale, type ModuleItem } from './content';
import { usePreferences } from './preferences';
import { moduleVisuals, type Block, type L } from './moduleVisuals';
import { Mark } from './Mark';

const pick = (text: L, locale: Locale) => (typeof text === 'string' ? text : text[locale === 'ar' ? 1 : 0]);
const today = (calendar: 'gregory' | 'islamic-umalqura', locale: Locale) =>
  new Intl.DateTimeFormat(`${locale === 'ar' ? 'ar-SA' : 'en-GB'}-u-ca-${calendar}-nu-latn`, { day: 'numeric', month: 'long', year: 'numeric' }).format(new Date());

/** One generated block. Numbers stay left-to-right inside Arabic layouts. */
function BlockView({ block, locale }: { block: Block; locale: Locale }) {
  const p = (text: L) => pick(text, locale);
  switch (block.k) {
    case 'kpis': return <div className="mv-kpis">{block.items.map((item, i) => <div key={i} style={{ '--n': i } as CSSProperties}><small>{p(item.label)}</small><b><bdi dir="ltr">{item.value}</bdi>{item.unit && <em>{p(item.unit)}</em>}</b></div>)}</div>;
    case 'table': return <table className="mv-table"><thead><tr>{block.cols.map((col, i) => <th key={i}>{p(col)}</th>)}</tr></thead><tbody>{block.rows.map((row, r) => <tr key={r} style={{ '--n': r } as CSSProperties}>{row.map((cell, c) => <td key={c}><bdi>{p(cell)}</bdi></td>)}</tr>)}</tbody></table>;
    case 'flow': return <ol className="mv-flow">{block.steps.map((step, i) => <li key={i} className={i < block.active ? 'done' : i === block.active ? 'active' : ''} style={{ '--n': i } as CSSProperties}><span className="mv-node">{i < block.active ? <Check size={11}/> : i + 1}</span><span>{p(step)}</span></li>)}</ol>;
    case 'levels': return <div className="mv-levels">{block.items.map((item, i) => <div key={i} className={item.low ? 'low' : ''} style={{ '--n': i, '--w': `${(item.value / item.max) * 100}%` } as CSSProperties}><div className="mv-level-head"><span>{p(item.label)}</span>{item.note && <small>{p(item.note)}</small>}</div><span className="mv-track"><i/></span></div>)}</div>;
    case 'bars': { const top = Math.max(...block.values) || 1; return <figure className="mv-bars"><figcaption>{p(block.caption)}</figcaption><div className="mv-bar-row">{block.values.map((value, i) => <div key={i} className="mv-bar" style={{ '--n': i, '--h': `${Math.max(2, (value / top) * 100)}%` } as CSSProperties}><span className="mv-bar-value" dir="ltr">{value}</span><span className="mv-bar-track"><i/></span><small>{p(block.labels[i])}</small></div>)}</div></figure>; }
    case 'chat': return <div className="mv-chat">{block.turns.map((turn, i) => <p key={i} className={turn.ai ? 'ai' : 'you'} style={{ '--n': i } as CSSProperties}>{turn.ai && <Mark size={14}/>}<span>{p(turn.text)}</span></p>)}</div>;
    case 'checks': return <ul className="mv-checks">{block.items.map((item, i) => <li key={i} className={item.state} style={{ '--n': i } as CSSProperties}>{item.state === 'done' ? <Check size={13}/> : item.state === 'review' ? <Clock3 size={13}/> : <Circle size={13}/>}<span>{p(item.text)}</span></li>)}</ul>;
    case 'fields': return <dl className="mv-fields">{block.items.map((item, i) => <div key={i} style={{ '--n': i } as CSSProperties}><dt>{p(item.label)}</dt><dd><bdi>{typeof item.value === 'object' && 'date' in item.value ? today(item.value.date, locale) : p(item.value as L)}</bdi></dd></div>)}</dl>;
    case 'diff': return <div className="mv-diff"><small>{p(block.label)}</small><div><s><bdi>{p(block.before)}</bdi></s><ArrowRight className="mv-diff-arrow" size={14}/><b><bdi>{p(block.after)}</bdi></b></div></div>;
    case 'doc': return <div className="mv-doc"><div className="mv-doc-head"><span className="mv-logo"/><span className="mv-doc-lines"><i/><i/></span></div><span className="mv-doc-band"/><span className="mv-doc-row"/><span className="mv-doc-row"/><span className="mv-doc-row short"/></div>;
  }
}

/**
 * a2ui-style generated view for one module: the request types into the bar, then the view
 * composes block by block. Scripted sample content from moduleVisuals.ts, not a live model.
 */
export function ModuleVisual({ item }: { item: ModuleItem }) {
  const locale = usePreferences(s => s.locale);
  const spec = moduleVisuals[item.id];
  const prompt = spec.prompt[locale === 'ar' ? 1 : 0];
  const ref = useRef<HTMLDivElement>(null);
  const [seen, setSeen] = useState(false);
  const [typed, setTyped] = useState('');
  const [shown, setShown] = useState(0);
  // The first view composes when it scrolls into view, not off-screen at page load.
  useEffect(() => {
    if (seen || !ref.current) return;
    const observer = new IntersectionObserver(([entry]) => { if (entry.isIntersecting) { setSeen(true); observer.disconnect(); } }, { rootMargin: '0px 0px -15% 0px' });
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [seen]);
  useEffect(() => {
    if (!seen) return;
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) { setTyped(prompt); setShown(spec.blocks.length); return; }
    const chars = Array.from(prompt), step = Math.max(12, Math.min(24, 700 / chars.length));
    const timers = chars.map((_, i) => window.setTimeout(() => setTyped(chars.slice(0, i + 1).join('')), 80 + i * step));
    const sent = 80 + chars.length * step + 200;
    spec.blocks.forEach((_, i) => timers.push(window.setTimeout(() => setShown(i + 1), sent + 150 + i * 380)));
    setTyped(''); setShown(0);
    return () => timers.forEach(clearTimeout);
  }, [seen, item.id, prompt, spec]);
  const ready = shown >= spec.blocks.length;
  return <div ref={ref} className="module-visual" data-module={item.id} data-ready={ready} aria-hidden="true">
    <div className="mv-bar-top"><span className="mv-status">{ready ? <Check size={11}/> : <LoaderCircle className="loading-icon" size={11}/>}<bdi>Seshna</bdi>&nbsp;·&nbsp;{t(locale, ready ? 'ui.generated' : 'ui.generating')}</span><span className="mv-sample">{t(locale, 'visual.sample')}</span></div>
    <div className="mv-ask"><Mark size={14}/><bdi dir="auto">{typed}{!typed || typed !== prompt ? <span className="caret"/> : null}</bdi></div>
    <h4 className="mv-title">{t(locale, item.titleKey)}</h4>
    <div className="mv-blocks">{spec.blocks.map((block, i) => <div key={`${item.id}-${i}`} className={`mv-block ${i < shown ? 'in' : ''}`}>{i < shown ? <BlockView block={block} locale={locale}/> : <div className="mv-skeleton"><span/><span/></div>}</div>)}</div>
  </div>;
}

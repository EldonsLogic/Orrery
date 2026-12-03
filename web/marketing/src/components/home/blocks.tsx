'use client';

import { useEffect, useState, type CSSProperties } from 'react';
import { ArrowRight, Check, Circle, Clock3 } from 'lucide-react';
import type { Block } from '../../site/home';
import { useHome } from './HomeContext';
import { Mark } from './Mark';

const n = (i: number) => ({ '--n': i }) as CSSProperties;

/** Today's date in the page language, computed after mount (it would differ between build time and the visitor's day). */
function DateValue({ calendar }: { calendar: 'gregory' | 'islamic-umalqura' }) {
  const { locale } = useHome();
  const [text, setText] = useState('');
  useEffect(() => {
    setText(new Intl.DateTimeFormat(`${locale === 'ar' ? 'ar-SA' : 'en-GB'}-u-ca-${calendar}-nu-latn`, { day: 'numeric', month: 'long', year: 'numeric' }).format(new Date()));
  }, [locale, calendar]);
  return <>{text || '—'}</>;
}

/** One generated block, built as DOM (never an image). Numbers stay left-to-right inside Arabic layouts. */
export function BlockView({ block }: { block: Block }) {
  switch (block.k) {
    case 'kpis': return <div className="h-kpis">{block.items.map((item, i) => <div key={i} style={n(i)}><small>{item.label}</small><b><bdi dir="ltr">{item.value}</bdi>{item.unit && <em>{item.unit}</em>}</b></div>)}</div>;
    case 'table': return <table className="h-table"><thead><tr>{block.cols.map((col, i) => <th key={i}>{col}</th>)}</tr></thead><tbody>{block.rows.map((row, r) => <tr key={r} style={n(r)}>{row.map((cell, c) => <td key={c}><bdi>{cell}</bdi></td>)}</tr>)}</tbody></table>;
    case 'flow': return <ol className="h-flow">{block.steps.map((step, i) => <li key={i} className={i < block.active ? 'done' : i === block.active ? 'active' : ''} style={n(i)}><span className="h-node">{i < block.active ? <Check size={11} /> : i + 1}</span><span>{step}</span></li>)}</ol>;
    case 'levels': return <div className="h-levels">{block.items.map((item, i) => <div key={i} className={item.low ? 'low' : ''} style={{ ...n(i), '--w': `${(item.value / item.max) * 100}%` } as CSSProperties}><div className="h-level-head"><span>{item.label}</span>{item.note && <small>{item.note}</small>}</div><span className="h-track-bar"><i /></span></div>)}</div>;
    case 'bars': { const top = Math.max(...block.values) || 1; return <figure className="h-bars"><figcaption>{block.caption}</figcaption><div className="h-bar-row">{block.values.map((value, i) => <div key={i} className="h-bar" style={{ ...n(i), '--h': `${Math.max(2, (value / top) * 100)}%` } as CSSProperties}><span className="h-bar-value" dir="ltr">{value}</span><span className="h-bar-track"><i /></span><small>{block.labels[i]}</small></div>)}</div></figure>; }
    case 'chat': return <div className="h-chat">{block.turns.map((turn, i) => <p key={i} className={turn.ai ? 'ai' : 'you'} style={n(i)}>{turn.ai && <Mark size={14} />}<span>{turn.text}</span></p>)}</div>;
    case 'checks': return <ul className="h-checks">{block.items.map((item, i) => <li key={i} className={item.state} style={n(i)}>{item.state === 'done' ? <Check size={13} /> : item.state === 'review' ? <Clock3 size={13} /> : <Circle size={13} />}<span>{item.text}</span></li>)}</ul>;
    case 'fields': return <dl className="h-fields">{block.items.map((item, i) => <div key={i} style={n(i)}><dt>{item.label}</dt><dd><bdi>{typeof item.value === 'object' ? <DateValue calendar={item.value.date} /> : item.value}</bdi></dd></div>)}</dl>;
    case 'diff': return <div className="h-diff"><small>{block.label}</small><div><s><bdi>{block.before}</bdi></s><ArrowRight className="h-diff-arrow" size={14} /><b><bdi>{block.after}</bdi></b></div></div>;
    case 'doc': return <div className="h-doc"><div className="h-doc-head"><span className="h-doc-logo" /><span className="h-doc-lines"><i /><i /></span></div><span className="h-doc-band" /><span className="h-doc-row" /><span className="h-doc-row" /><span className="h-doc-row short" /></div>;
  }
}

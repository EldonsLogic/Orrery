'use client';

import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { ArrowDown, Check } from 'lucide-react';
import { useT } from './HomeContext';

/** The story in order: chapter id, section anchor. Ids match the section `id`s on the page. */
export const CHAPTERS = ['problem', 'setup', 'daily', 'platform', 'trust'] as const;
export type Chapter = (typeof CHAPTERS)[number];
const num = (id: Chapter) => String(CHAPTERS.indexOf(id) + 1).padStart(2, '0');

/** Chapter label above a section heading: "02 · Set up". Plain text, so it is in the server HTML. */
export function ChapterTag({ id }: { id: Chapter }) {
  const t = useT();
  return <span className="h-chapter-tag"><span dir="ltr">{num(id)}</span> · {t(`chapter.${id}.label`)}</span>;
}

/** Subtle link at the end of a chapter that leads into the next one. */
export function ChapterBridge({ id }: { id: Exclude<Chapter, 'trust'> }) {
  const t = useT();
  const next = CHAPTERS[CHAPTERS.indexOf(id) + 1];
  return <a className="h-bridge" href={`#${next}`}>{t('chapter.next')}: {t(`chapter.${id}.next`)}<ArrowDown size={14} aria-hidden="true" /></a>;
}

/**
 * Slim chapter bar under the site header: shown from the end of the hero to the start of the closing, the current chapter
 * highlighted, with a thin line showing how far through the story the visitor is. Wide screens only (CSS).
 */
export function ChapterBar() {
  const t = useT();
  const [on, setOn] = useState(false);
  const [active, setActive] = useState<Chapter>('problem');
  const bar = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const main = document.getElementById('main');
    const first = document.getElementById('problem'), last = main?.lastElementChild;
    if (!main || !first || !last) return;
    const update = () => {
      const probe = (bar.current?.getBoundingClientRect().bottom ?? 0) || 100;
      const top = first.getBoundingClientRect().top, end = last.getBoundingClientRect().top;
      setOn(top <= probe && end > probe);
      bar.current?.style.setProperty('--p', String(Math.min(1, Math.max(0, (probe - top) / (end - top || 1)))));
    };
    update();
    addEventListener('scroll', update, { passive: true });
    addEventListener('resize', update);
    const observer = new IntersectionObserver((entries) => {
      for (const e of entries) if (e.isIntersecting) setActive(e.target.id as Chapter);
    }, { rootMargin: '-30% 0px -60% 0px' });
    CHAPTERS.forEach((id) => { const el = document.getElementById(id); if (el) observer.observe(el); });
    return () => { removeEventListener('scroll', update); removeEventListener('resize', update); observer.disconnect(); };
  }, []);

  const at = CHAPTERS.indexOf(active);
  return (
    <div className="h-chapters" data-on={on}>
      <nav ref={bar} className="h-chapters-bar" aria-label={t('chapter.nav')} style={{ '--p': 0 } as CSSProperties}>
        <span className="h-chapters-title">{t('chapter.title')}</span>
        <ol>{CHAPTERS.map((id, i) => {
          const state = i < at ? 'done' : i === at ? 'active' : 'next';
          return (
            <li key={id} data-state={state}>
              <a href={`#${id}`} aria-current={state === 'active' ? 'step' : undefined}>
                <span className="h-chapters-node" dir="ltr" aria-hidden="true">{state === 'done' ? <Check size={12} strokeWidth={3} /> : i + 1}</span>
                <span className="h-chapters-label">{t(`chapter.${id}.label`)}</span>
              </a>
            </li>
          );
        })}</ol>
      </nav>
    </div>
  );
}

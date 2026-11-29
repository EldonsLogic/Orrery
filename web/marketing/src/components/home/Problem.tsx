'use client';

import type { CSSProperties } from 'react';
import { ConvergeVisual } from './ConvergeVisual';
import { ChapterBridge, ChapterTag } from './Chapters';
import { BODY_MS, Gen, HEAD_MS, words } from './Gen';
import { useT } from './HomeContext';
import { useGenerate } from './hooks';
import { Mark } from './Mark';

/** Problem story: text streams in, the pains write themselves in parallel, then tools converge into one. */
export function Problem() {
  const t = useT();
  const title = t('problem.title'), description = t('problem.description');
  const descBase = words(title) * HEAD_MS, cardsBase = descBase + 300;
  const gen = useGenerate<HTMLDivElement>(cardsBase + 1600);
  const shift = useGenerate<HTMLDivElement>(1800);
  return (
    <section id="problem" className="h-section h-problem">
      <div className="s-container">
        <div ref={gen.ref} className={gen.className}>
          <div className="h-problem-intro">
            <div><ChapterTag id="problem" /><h2 className="s-h2"><Gen text={title} /></h2></div>
            <p><Gen text={description} base={descBase} /></p>
          </div>
          <div className="h-pains">{[1, 2, 3].map((index, n) => {
            const base = cardsBase + n * 120, heading = t(`problem.pain${index}.title`);
            return (
              <article key={index} className="gen-card" style={{ '--base': `${base}ms` } as CSSProperties}>
                <span className="h-pain-rule" />
                <h3 className="s-h3"><Gen text={heading} base={base} /></h3>
                <p><Gen text={t(`problem.pain${index}.description`)} base={base + words(heading) * BODY_MS} /></p>
              </article>
            );
          })}</div>
        </div>
        <ConvergeVisual />
        <div ref={shift.ref} className={`h-shift ${shift.className}`}>
          <span className="h-shift-mark"><Mark size={30} /></span>
          <h3 className="s-h3"><Gen text={t('shift.title')} /></h3>
          <p><Gen text={t('shift.description')} base={words(t('shift.title')) * BODY_MS} /></p>
        </div>
        <ChapterBridge id="problem" />
      </div>
    </section>
  );
}

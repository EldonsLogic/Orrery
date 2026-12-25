'use client';

import { useRef } from 'react';
import { Check, FileText, Lock, ScrollText, UserCheck } from 'lucide-react';
import { useT } from './HomeContext';
import { useLoop, useReduced } from './hooks';

const ICONS = [FileText, Lock, UserCheck, ScrollText];

/** Trust: a purchase order travels from AI draft, to fixed-rule maths, to a person, to the audit trail. */
export function TrustPipeline() {
  const t = useT();
  const ref = useRef<HTMLDivElement>(null);
  const { tick } = useLoop(ref, 1600, 5, true); // once, then it stands still (WCAG 2.2.2)
  const reduced = useReduced();
  const stage = reduced ? 4 : tick; // 0..3 active stage, 4 = all done
  return (
    <div ref={ref} className="h-pipeline" data-stage={stage} aria-hidden="true">
      <span className="h-caption">{t('pipe.title')}</span>
      <ol className="h-pipeline-steps">{[1, 2, 3, 4].map((n, i) => {
        const Icon = ICONS[i];
        const state = stage > i || stage === 4 ? 'done' : stage === i ? 'active' : 'waiting';
        return (
          <li key={n} className={`h-pipe-step ${state}`}>
            <div className="h-pipe-head"><span className="h-pipe-icon"><Icon size={16} /></span><div><b>{t(`pipe.s${n}`)}</b><small>{t(`pipe.s${n}d`)}</small></div></div>
            <div className="h-pipe-body">
              {n === 1 && <div className="h-pipe-draft"><span /><span /><span /></div>}
              {n === 2 && <dl className="h-pipe-math"><div><dt>{t('pipe.subtotal')}</dt><dd dir="ltr">10,500.00</dd></div><div><dt>{t('pipe.vat')}</dt><dd dir="ltr">1,575.00</dd></div><div><dt>{t('pipe.total')}</dt><dd dir="ltr">12,075.00</dd></div></dl>}
              {n === 3 && <span className="h-pipe-approve">{state === 'done' ? <><Check size={13} />{t('pipe.approved')}</> : t('pipe.approve')}</span>}
              {n === 4 && <span className="h-pipe-log"><Check size={12} />{t('pipe.log')}</span>}
            </div>
          </li>
        );
      })}</ol>
    </div>
  );
}

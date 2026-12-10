'use client';

import { useEffect, useRef, useState } from 'react';
import type { Row } from '../../../site/content';
import { stripRich } from '../../../site/rich';
import { Rich } from './Rich';
import { StatusMark } from './StatusMark';

export interface DemoLabels { title: string; label: string; you: string; sesh: string; draft: string; awaiting: string; approved: string }
export interface DemoProps { labels: DemoLabels; request: string; reply: string; draft: Row[]; approves: string }

// "The assistant in action": the request types into the chat, the assistant replies, the draft builds line by line, the chip flips to
// approved, then it loops. The server HTML holds every word in its final state, so it reads fully without JS. Once
// mounted, and only when motion is allowed, a timer walks `stage` from 0 upward while the panel is on screen.
// Stages: 0 typing, 1 reply, 2..n+1 draft rows, n+2 pending approval, n+3 approved. Motion is opacity/transform only.
const STATIC = Number.MAX_SAFE_INTEGER;
const TYPE_MS = 26;
const STEP_MS = 650;
const HOLD_MS = 4200;

export function SeshDemo({ labels, request, reply, draft, approves }: DemoProps) {
  const text = Array.from(stripRich(request));
  const root = useRef<HTMLElement | null>(null);
  const [stage, setStage] = useState(STATIC);
  const [typed, setTyped] = useState(text.length);
  const [visible, setVisible] = useState(false);
  const [live, setLive] = useState(false);
  const last = draft.length + 3;

  useEffect(() => {
    const el = root.current;
    if (!el || typeof IntersectionObserver === 'undefined' || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    setLive(true);
    setStage(0);
    setTyped(0);
    const io = new IntersectionObserver(([e]) => setVisible(e.isIntersecting), { threshold: 0.25 });
    io.observe(el);
    return () => io.disconnect();
  }, []);

  useEffect(() => {
    if (!live || !visible) return;
    let id: number;
    if (stage === 0) {
      id = window.setTimeout(() => (typed < text.length ? setTyped(typed + 1) : setStage(1)), typed < text.length ? TYPE_MS : STEP_MS);
    } else if (stage < last) {
      id = window.setTimeout(() => setStage(stage + 1), STEP_MS);
    } else {
      id = window.setTimeout(() => { setTyped(0); setStage(0); }, HOLD_MS);
    }
    return () => window.clearTimeout(id);
  }, [live, visible, stage, typed, text.length, last]);

  const on = (at: number) => stage >= at;
  const approved = stage >= last;
  const done = stage >= draft.length + 2;
  return (
    <aside ref={root} className="s-demo" data-live={live} aria-label={labels.label}>
      <header className="s-demo-head">
        <StatusMark state={approved ? 'solid' : 'half'} className="s-demo-mark" />
        <span>{labels.title}</span>
      </header>
      <div className="s-demo-chat">
        <div className="s-msg s-msg-you">
          <span className="s-msg-who">{labels.you}</span>
          <p className="s-msg-text">
            <span className="s-ghost">{text.join('')}</span>
            <span className="s-typed" aria-hidden="true">{text.slice(0, typed).join('')}{live && stage === 0 && <i className="s-caret" />}</span>
          </p>
        </div>
        <div className="s-msg s-msg-sesh" data-on={on(1)}>
          <span className="s-msg-who">{labels.sesh}</span>
          <p className="s-msg-text"><Rich text={reply} /></p>
        </div>
      </div>
      <div className="s-card" data-on={on(2)}>
        <div className="s-card-head"><span>{labels.draft}</span><span className="s-card-tag">{labels.sesh}</span></div>
        <ul className="s-rows">
          {draft.map((r, i) => (
            <li key={r.label} className="s-row" data-on={on(i + 2)} data-total={i === draft.length - 1}>
              <span>{r.label}</span>
              <span className="s-num" dir="ltr">{r.value}</span>
            </li>
          ))}
        </ul>
      </div>
      <div className="s-approve" data-on={done} data-approved={approved}>
        <span className="s-chip">
          <StatusMark state={approved ? 'solid' : 'half'} className="s-chip-mark" />
          <span>{approved ? labels.approved : labels.awaiting}</span>
        </span>
        <p className="s-approve-note"><Rich text={approves} /></p>
      </div>
    </aside>
  );
}

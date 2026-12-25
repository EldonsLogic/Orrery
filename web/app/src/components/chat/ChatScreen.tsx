'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { followsStream, landing } from '../../chat/follow';
import { useTranslations } from 'next-intl';
import { useChat } from '../../chat/useChat';
import { suggestionKeys } from '../../chat/suggestions';
import { plainText } from '../../chat/text';
import type { ChatMessage, ChatPort } from '../../chat/types';
import { demoNext, type DemoConversation } from '../../demo/api';
import { isAnswer, NextSteps } from '../../demo/NextSteps';
import { Mark } from '../../ui';
import { cx } from '../../ui/cx';
import { ApprovalCard, ChatError, ClarifyPrompt, ConfirmCard } from './Cards';
import { Composer } from './Composer';
import { ActivityList, brand, MessageList, Thinking } from './Messages';
import styles from './Chat.module.css';

export type ChatScreenProps = {
  port: ChatPort;
  roles: ReadonlyArray<string>;
  /** The online judge demo: the interview only, opening on what was said before. */
  demo?: DemoConversation;
};

/** Two places on the page closer than this many pixels are the same one: browsers scroll by parts of a pixel. */
const NEAR = 2;
/** Pixels that stay free between the top bar and the first line of a reply, beside the row's own margin. */
const AIR = 8;
const reducedMotion = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

/** How far the newest reply begins below the top of the screen, less the room for the top bar: its row says how much
 * (scroll margin). */
const newestReply = (dock: HTMLElement | null) => dock?.closest('section')?.querySelector<HTMLElement>('ol > li:last-child[data-role="assistant"]');
function replyStart(dock: HTMLElement | null) {
  const row = newestReply(dock);
  return row ? row.getBoundingClientRect().top - (parseFloat(getComputedStyle(row).scrollMarginTop) || 0) : undefined;
}

/** The room the name takes above the first line of the newest reply, less a little air below the top bar. */
function nameRoom(dock: HTMLElement | null) {
  const row = newestReply(dock);
  const line = row?.querySelector('p');
  return row && line ? Math.max(0, line.getBoundingClientRect().top - row.getBoundingClientRect().top - AIR) : 0;
}

/** Move the page to the newest turn (`landing`), or to its end (`toEnd`). */
function land(dock: HTMLElement | null, behavior: ScrollBehavior, toEnd = false) {
  const start = toEnd ? undefined : replyStart(dock);
  const { innerHeight, scrollY } = window;
  const top = landing({
    innerHeight,
    scrollY,
    scrollHeight: document.documentElement.scrollHeight,
    replyTop: start === undefined ? undefined : start + scrollY,
    give: nameRoom(dock),
  });
  if (top !== null) window.scrollTo?.({ top, behavior });
}

/**
 * One chat for every role (ADR-0004). It shows what the server streams and decides nothing itself. Layout: one calm
 * column (the chat measure), Seshna turns at full width with the mark, the person's turns as a pill at the end side, and
 * the composer docked at the bottom in glass.
 */
export function ChatScreen({ port, roles, demo }: ChatScreenProps) {
  const t = useTranslations('chat');
  const td = useTranslations('demo');
  const { state, wait, send, cancel, respond, setMode } = useChat(port);
  const running = state.run !== 'idle';
  const keys = suggestionKeys(roles);
  const input = useRef<HTMLTextAreaElement>(null);
  const streaming = state.messages.some((m) => m.streaming);
  const last = state.messages.at(-1);

  // The demo offers the next step below the latest message. The service names it, once the reply is complete; the steps
  // belong to that message alone, so none stands under a newer one.
  const online = demo !== undefined;
  const count = state.messages.length;
  const [offer, setOffer] = useState<{ at: number; steps: ReadonlyArray<string> }>({ at: -1, steps: [] });
  useEffect(() => {
    if (!online || running) return;
    const abort = new AbortController();
    void demoNext(abort.signal).then((steps) => !abort.signal.aborted && setOffer({ at: count, steps }));
    return () => abort.abort();
  }, [online, running, count]);
  const steps = running || offer.at !== count ? [] : offer.steps;

  // What takes the focus in the messages scrolls clear of the docked message box and of the next steps held above it:
  // Chat.module.css reads their real heights, and none for the box on a short screen, where it is not docked. Set here and not on the whole page, where every typed
  // letter would scroll the page to bring the box clear of itself.
  const dock = useRef<HTMLDivElement>(null);
  const hold = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const box = dock.current;
    if (!box || typeof ResizeObserver === 'undefined') return;
    const chat = box.closest('section')!.style;
    const fit = () => {
      chat.setProperty('--dock-block', getComputedStyle(box).position === 'sticky' ? `${box.offsetHeight}px` : '');
      chat.setProperty('--hold-block', hold.current ? `${hold.current.offsetHeight}px` : '');
    };
    const watch = new ResizeObserver(fit);
    watch.observe(box);
    if (hold.current) watch.observe(hold.current);
    window.addEventListener('resize', fit);
    return () => {
      watch.disconnect();
      window.removeEventListener('resize', fit);
    };
  }, []);

  // Keep the newest turn in view as it arrives: scroll the page to its end, so the last turn sits just above the docked
  // composer (instantly when the reader prefers reduced motion). A reply longer than the screen lands at its first line.
  const pinned = useRef(true);
  const turns = useRef(0);
  const landed = useRef(-1);
  const asked = useRef(state.confirm);
  useEffect(() => {
    const onScroll = () => {
      pinned.current = followsStream({ innerHeight: window.innerHeight, scrollY: window.scrollY, scrollHeight: document.documentElement.scrollHeight });
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);
  useEffect(() => {
    if (state.messages.length === 0 && steps.length === 0) return;
    // A new turn the reader just sent re-pins; otherwise follow only while pinned (instant, so a smooth scroll in flight cannot unpin).
    const sent = state.messages.length > turns.current && last?.role === 'user';
    turns.current = state.messages.length;
    // A card that waits for a yes is met at its buttons, also by a reader who is still where the reply landed: what the
    // yes is for has to be read with them, so they are never held apart from the card.
    const asks = state.confirm !== null && state.confirm !== asked.current;
    asked.current = state.confirm;
    if (sent || (asks && Math.abs(window.scrollY - landed.current) < NEAR)) pinned.current = true;
    if (!pinned.current) return;
    land(dock.current, sent && !reducedMotion() ? 'smooth' : 'auto', asks);
    landed.current = window.scrollY;
  }, [state.messages.length, last?.text.length, state.confirm, state.approvals.length, state.errorCode, state.clarifyKey, steps.length]);

  // An answer (`isAnswer`) waits below the last line of its reply. Once it has come into sight there, and the end of the
  // reply with it, it is held above the message box like the pages to open are from the start. It is a button in its own
  // place all along, so a key, a screen reader and any browser reach it; nothing is held where the box cannot be measured.
  const answers = steps.some(isAnswer);
  const [met, setMet] = useState(-1);
  const held = steps.length > 0 && (!answers || met === count) && typeof ResizeObserver !== 'undefined';
  useEffect(() => {
    const strip = hold.current;
    const box = dock.current;
    if (!answers || met === count || !strip || !box) return;
    /** How much of the strip is still behind the message box or below the screen. */
    const hidden = () => strip.getBoundingClientRect().bottom - Math.min(box.getBoundingClientRect().top, window.innerHeight);
    // Whoever has read on to the end of the reply already sees the answer come in below it.
    const rest = hidden();
    if (rest <= strip.getBoundingClientRect().height && (replyStart(box) ?? 0) < -NEAR) window.scrollTo({ top: window.scrollY + rest, behavior: 'auto' });
    const look = () => {
      if (hidden() < NEAR) setMet(count);
    };
    look();
    window.addEventListener('scroll', look, { passive: true });
    window.addEventListener('resize', look);
    return () => {
      window.removeEventListener('scroll', look);
      window.removeEventListener('resize', look);
    };
  }, [answers, met, count]);

  // Phones, emails and the like are stored as a marker (services/operate/privacy/mask.py); the reader sees a word.
  const before = useMemo<ChatMessage[]>(
    () => (demo?.turns ?? []).map((m, i) => ({ id: `before-${i}`, role: m.role, text: plainText(m.text).replace(/\[pd:[a-z]+\]/g, () => td('chat.hidden')), streaming: false })),
    [demo, td],
  );
  // A conversation that comes back opens on its latest message, at its first line when it is long.
  const returning = before.length > 0;
  const started = useRef(false); // by the sample company's button, which goes away with the greeting
  useEffect(() => {
    if (returning) land(dock.current, 'auto');
  }, [returning]);
  const messages = before.length ? [...before, ...state.messages] : state.messages;
  const empty = messages.length === 0 && !running;
  const prompts = demo ? [{ key: 'example', label: td('chat.example'), text: td('chat.exampleText') }] : keys.map((k) => ({ key: k, label: t(`suggestions.${k}`), text: t(`suggestions.${k}`) }));
  return (
    <section aria-labelledby="chat-title" className={styles.page}>
      <h1 id="chat-title" className={styles.srOnly}>
        {t('title')}
      </h1>
      <div className={styles.column}>
        {empty ? (
          <div className={styles.empty}>
            <Mark upper="solid" lower="solid" size={32} />
            <h2 className={styles.emptyTitle}>{demo ? td('chat.title') : t('empty.title')}</h2>
            <p className={styles.emptyIntro}>{demo ? td('chat.intro') : t.rich('empty.intro', { brand })}</p>
            <ul className={styles.prompts} aria-label={t('empty.suggestions')}>
              {prompts.map((p) => (
                <li key={p.key}>
                  <button type="button" className={styles.prompt} onClick={() => {
                      started.current = online;
                      send(p.text);
                    }}>
                    {p.label}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <>
            {demo?.older ? <p className={styles.system}>{td('chat.older')}</p> : null}
            <MessageList messages={messages} />
          </>
        )}
        {/* Approvals stay listed from earlier turns, so they come before the live run and its confirmation. */}
        {state.approvals.map((a) => (
          <ApprovalCard key={a.approvalId} approval={a} />
        ))}
        {running && !streaming ? <Thinking label={state.run === 'cancelling' ? t('stream.cancelling') : t.rich('stream.working', { brand })} /> : null}
        <ActivityList steps={state.activity} open={running} />
        {/* Persistent polite live region: a card that appears after the user acts elsewhere is announced. */}
        <div aria-live="polite" aria-atomic="false" className={styles.cards}>
          {state.clarifyKey ? <ClarifyPrompt clarifyKey={state.clarifyKey} /> : null}
          {state.confirm ? (
            <ConfirmCard
              confirm={state.confirm}
              onAnswer={(ok) => respond((state.confirm as { confirmId: string }).confirmId, ok)}
              onEdit={() => {
                respond((state.confirm as { confirmId: string }).confirmId, false);
                input.current?.focus();
              }}
            />
          ) : null}
        </div>
        {state.errorCode ? <ChatError code={state.errorCode} demo={online} /> : null}
      </div>
      {online ? <div ref={hold} className={cx(styles.hold, held && styles.held)}>{empty ? null : <NextSteps steps={steps} onSend={send} takeFocus={started.current} />}</div> : null}
      <div ref={dock} className={styles.dock}>
        <Composer ref={input} demo={demo !== undefined} mode={state.mode} running={running} hold={wait > 0} waitSeconds={state.retryAfter} onMode={setMode} onSend={send} onCancel={cancel} />
      </div>
    </section>
  );
}

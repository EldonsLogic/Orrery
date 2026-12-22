'use client';

import { useEffect, useRef } from 'react';
import { followsStream } from '../../chat/follow';
import { useTranslations } from 'next-intl';
import { useChat } from '../../chat/useChat';
import { suggestionKeys } from '../../chat/suggestions';
import type { ChatPort } from '../../chat/types';
import { Mark } from '../../ui';
import { ApprovalCard, ChatError, ClarifyPrompt, ConfirmCard } from './Cards';
import { Composer } from './Composer';
import { ActivityList, brand, MessageList, Thinking } from './Messages';
import styles from './Chat.module.css';

export type ChatScreenProps = {
  port: ChatPort;
  roles: ReadonlyArray<string>;
  /** The online judge demo: the interview only, opening on Seshna's latest reply ('' when there is none). */
  demo?: { opening: string };
};

const reducedMotion = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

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

  // Keep the newest turn in view as it arrives: scroll the page to its end, so the last turn sits just above the docked
  // composer (instantly when the reader prefers reduced motion).
  const pinned = useRef(true);
  const turns = useRef(0);
  useEffect(() => {
    const onScroll = () => {
      pinned.current = followsStream({ innerHeight: window.innerHeight, scrollY: window.scrollY, scrollHeight: document.documentElement.scrollHeight });
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);
  useEffect(() => {
    if (state.messages.length === 0) return;
    // A new turn the reader just sent re-pins; otherwise follow only while pinned (instant, so a smooth scroll in flight cannot unpin).
    const sent = state.messages.length > turns.current && last?.role === 'user';
    turns.current = state.messages.length;
    if (sent) pinned.current = true;
    if (!pinned.current) return;
    window.scrollTo?.({ top: document.documentElement.scrollHeight, behavior: sent && !reducedMotion() ? 'smooth' : 'auto' });
  }, [state.messages.length, last?.text.length, state.confirm, state.approvals.length, state.errorCode, state.clarifyKey]);

  const messages = demo?.opening ? [{ id: 'opening', role: 'assistant' as const, text: demo.opening, streaming: false }, ...state.messages] : state.messages;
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
                  <button type="button" className={styles.prompt} onClick={() => send(p.text)}>
                    {p.label}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <MessageList messages={messages} />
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
        {state.errorCode ? <ChatError code={state.errorCode} /> : null}
      </div>
      <div className={styles.dock}>
        <Composer ref={input} demo={demo !== undefined} mode={state.mode} running={running} hold={wait > 0} waitSeconds={state.retryAfter} onMode={setMode} onSend={send} onCancel={cancel} />
      </div>
    </section>
  );
}

'use client';

import { forwardRef, useEffect, useRef, useState } from 'react';
import { useTranslations } from 'next-intl';
import { Button, Icon, VisuallyHidden } from '../../ui';
import { composerKeyAction } from '../../chat/text';
import { PHONE_QUERY, useMedia } from '../../lib/useMedia';
import { MAX_MESSAGE_LENGTH, MODES, type ChatMode } from '../../chat/types';
import styles from './Chat.module.css';

export type ComposerProps = {
  mode: ChatMode;
  running: boolean;
  /** A rate-limit wait is running (SEC-009): the person can keep typing but not send. */
  hold?: boolean;
  /** The wait the server asked for, in seconds; named once in the status line. */
  waitSeconds?: number;
  onMode: (m: ChatMode) => void;
  onSend: (text: string) => boolean;
  onCancel: () => void;
  /** The online judge demo: no modes, and the shorter limit of its service. */
  demo?: boolean;
};

const DEMO_LENGTH = 2000; // MAX_MESSAGE in services/studio/online.py


/**
 * The composer, docked at the bottom of the chat in the glass material: the message box with the mode and the send (or
 * stop) button inside it, the active mode explained underneath. Enter sends, Shift+Enter is a new line, IME-safe.
 */
export const Composer = forwardRef<HTMLTextAreaElement, ComposerProps>(function Composer({ mode, running, hold = false, waitSeconds, onMode, onSend, onCancel, demo = false }, ref) {
  const max = demo ? DEMO_LENGTH : MAX_MESSAGE_LENGTH;
  const countFrom = Math.floor(max * 0.9); // the count shows only near the limit, so the composer stays quiet
  const td = useTranslations('demo.chat');
  const t = useTranslations('chat.composer');
  const tm = useTranslations('chat.mode');
  const [text, setText] = useState('');
  const phone = useMedia(PHONE_QUERY);
  const area = useRef<HTMLTextAreaElement | null>(null);
  // Browsers without CSS `field-sizing: content` (Firefox, older Safari) grow the box from its content instead (PR 373 review Low 2).
  useEffect(() => {
    const el = area.current;
    if (!el || (typeof CSS !== 'undefined' && CSS.supports('field-sizing', 'content'))) return;
    el.style.blockSize = 'auto';
    el.style.blockSize = `${el.scrollHeight}px`;
  }, [text]);
  // A polite status names the wait when it starts and says so when it ends (not every second).
  const [waited, setWaited] = useState(false);
  useEffect(() => {
    if (hold) setWaited(true);
  }, [hold]);
  const status = hold ? t('wait', { seconds: waitSeconds ?? 0 }) : waited ? t('ready') : '';
  const submit = () => {
    if (!running && !hold && onSend(text)) setText('');
  };
  return (
    <form
      className={styles.composer}
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <div className={styles.field}>
        <label htmlFor="chat-input" className={styles.srOnly}>
          {t('label')}
        </label>
        <textarea
          ref={(el) => {
            area.current = el;
            if (typeof ref === 'function') ref(el);
            else if (ref) ref.current = el;
          }}
          id="chat-input"
          className={styles.textarea}
          // Only a letter decides the direction: with none ("auto" reads that as left to right) the box keeps the page's.
          dir={/\p{L}/u.test(text) ? 'auto' : undefined}
          rows={1}
          value={text}
          maxLength={max}
          readOnly={running}
          aria-disabled={running || undefined}
          placeholder={demo ? td('placeholder') : t(phone ? 'placeholderShort' : 'placeholder')}
          aria-describedby={demo ? 'chat-input-hint' : 'chat-input-hint chat-mode-description'}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (composerKeyAction({ key: e.key, shiftKey: e.shiftKey, isComposing: e.nativeEvent.isComposing, keyCode: e.keyCode }) === 'send') {
              e.preventDefault();
              submit();
            }
          }}
        />
        <div className={styles.bar}>
          {/* The mode as a segmented control: native radios (arrow keys move and select), one group, labelled and explained. */}
          {demo ? <span /> : <div role="radiogroup" aria-label={tm('label')} aria-describedby="chat-mode-hint" aria-disabled={running || undefined} className={styles.modes}>
            {MODES.map((m) => (
              <label key={m} className={styles.modeOption}>
                <input
                  type="radio"
                  name="chat-mode"
                  value={m}
                  checked={mode === m}
                  className={styles.modeInput}
                  onClick={(e) => {
                    if (running) e.preventDefault();
                  }}
                  onKeyDown={(e) => {
                    if (running && e.key !== 'Tab') e.preventDefault();
                  }}
                  onChange={() => {
                    if (!running) onMode(m);
                  }}
                />
                <span>{tm(`${m}.name`)}</span>
              </label>
            ))}
          </div>}
          <span className={styles.barEnd}>
            {text.length >= countFrom ? <span className={styles.count}>{t('count', { used: text.length, max })}</span> : null}
            {running ? (
              <Button variant="secondary" size="sm" className={styles.sendButton} onClick={onCancel}>
                <Icon name="stop" />
                <VisuallyHidden>{t('cancel')}</VisuallyHidden>
              </Button>
            ) : (
              <Button type="submit" size="sm" className={styles.sendButton} disabled={hold || !text.trim()} aria-describedby={hold ? 'chat-send-status' : undefined}>
                <Icon name="arrowUp" />
                <VisuallyHidden>{t('send')}</VisuallyHidden>
              </Button>
            )}
          </span>
        </div>
      </div>
      <p className={styles.hint}>
        {demo ? null : <span id="chat-mode-description">{tm(`${mode}.description`)}</span>}
        <span id="chat-input-hint" className={styles.keyHint}>
          {t('hint')}
        </span>
        <span id="chat-send-status" role="status" className={styles.srOnly}>
          {status}
        </span>
        {demo ? null : <VisuallyHidden id="chat-mode-hint">{tm('hint')}</VisuallyHidden>}
      </p>
    </form>
  );
});

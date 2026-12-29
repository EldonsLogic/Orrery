'use client';

import Link from 'next/link';
import { useEffect, useRef } from 'react';
import { useTranslations } from 'next-intl';
import { cx } from '../ui/cx';
import styles from '../components/chat/Chat.module.css';

type Step = { say: 'confirm' | 'usualReply' | 'noNumberReply' } | { href: string };
/** Every step the service can name (`next_steps` in services/studio/online.py): an answer to send, or a page to open. A new
 * page is one more row here and its words in the messages; an id without a row is left out. A choice of the question on the
 * screen has no row: `say:` and the words of the reply, which are the button's text and the answer. */
const STEPS: Readonly<Record<string, Step>> = {
  confirm: { say: 'confirm' },
  usual: { say: 'usualReply' },
  no_number: { say: 'noNumberReply' },
  plan: { href: '/blueprint/' },
  approval: { href: '/approval/' },
  try: { href: '/approval/try/' },
  practice: { href: '/practice/' },
};

const CHOICE = 'say:';

/** An answer is for the reply right above it, so that has to be read first; a page can be opened at any time. */
export const isAnswer = (id: string): boolean => id.startsWith(CHOICE) || (Object.hasOwn(STEPS, id) && 'say' in STEPS[id]!);

/** What the visitor can do next, below the reply or held above the message box (WEB-062): the main step first.
 * `takeFocus`: the button that started the conversation is gone, so the steps take its focus when they appear. */
export function NextSteps({ steps, onSend, takeFocus = false }: { steps: ReadonlyArray<string>; onSend: (text: string) => void; takeFocus?: boolean }) {
  const t = useTranslations('demo.chat.next');
  const group = useRef<HTMLDivElement>(null);
  const first = useRef(takeFocus);
  useEffect(() => {
    if (first.current) group.current?.focus({ preventScroll: true });
  }, []);
  const send = (text: string) => {
    group.current?.focus({ preventScroll: true });
    onSend(text);
  };
  return (
    // It stays in place while the reply is on its way and takes the focus of a pressed button, so the next step is one Tab away.
    <div ref={group} role="group" aria-label={t('label')} tabIndex={-1} className={styles.next}>
      {steps.map((id) => {
        if (id.startsWith(CHOICE)) {
          const words = id.slice(CHOICE.length);
          return (
            <button key={id} type="button" dir="auto" className={cx(styles.prompt, styles.choice)} onClick={() => send(words)}>
              {words}
            </button>
          );
        }
        const step = Object.hasOwn(STEPS, id) ? STEPS[id] : undefined;
        if (!step) return null;
        const label = t(id as 'plan');
        return 'href' in step ? (
          <Link key={id} href={step.href} className={styles.prompt}>
            {label}
          </Link>
        ) : (
          <button key={id} type="button" className={styles.prompt} onClick={() => send(t(step.say))}>
            {label}
          </button>
        );
      })}
    </div>
  );
}

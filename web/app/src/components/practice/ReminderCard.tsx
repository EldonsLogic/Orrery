'use client';

import Link from 'next/link';
import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Button, Spinner, VisuallyHidden } from '../../ui';
import { dayText } from '../../reports/format';
import { recordHref } from '../../records/href';
import { AskFigure } from './AskAnswer';
import type { Refusal } from './AskPort';
import { readReminders, type ReminderDraft, type Reminders } from './ReminderCardPort';
import { inLocale } from './words';
import styles from './Ask.module.css';

type State = { kind: 'loading' } | { kind: 'ready'; data: Reminders } | Refusal;
/** The look ahead beside the month's end: not asked for, on its way, shown, or failed (the month's end then stays). */
type Look = null | { kind: 'working' } | { kind: 'shown'; data: Reminders } | { kind: 'back' } | { kind: 'failed'; why: Refusal };

type DraftHeading = 'h2' | 'h3';

function Draft({ draft, label, ahead, heading: Heading }: { draft: ReminderDraft; label: string; ahead: string | undefined; heading: DraftHeading }) {
  const t = useTranslations('practiceReminders');
  const locale = useLocale();
  const id = useId();
  const [lang, setLang] = useState(draft.lang); // the customer's language first
  const [copied, setCopied] = useState<'copied' | 'notCopied' | null>(null);
  const other = lang === 'ar' ? 'en' : 'ar';
  const mark = t(`copyMark.${lang}`); // in the language of the letter, so that the text says what it is wherever it is pasted
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(`${mark}\n\n${draft.subject[lang]}\n\n${draft.text[lang]}`);
      setCopied('copied');
    } catch {
      setCopied('notCopied');
    }
  };
  return (
    <li className={styles.draft} aria-labelledby={id}>
      <span className={styles.label}>{label}</span>
      {ahead ? <p className={styles.quiet}>{t('lookingAhead', { day: dayText(ahead, locale) })}</p> : null}
      <Heading id={id} className={styles.answerTitle}>
        {t.rich('draft', { name: inLocale(draft.partyName, locale), invoice: draft.invoice, doc: (chunks) => <bdi dir="ltr" className={styles.sum}>{chunks}</bdi> })}
      </Heading>
      <p className={styles.quiet}>
        <span>
          {t('open')}: <AskFigure value={{ amount: draft.amount, currency: draft.currency }} />
        </span>
        <span>{t('due', { day: dayText(draft.dueDate, locale) })}</span>
        <span>{t(`language.${lang}`)}</span>
      </p>
      {draft.paymentsWaiting.map((p) => (
        <p key={p.id}>
          {t.rich('payment', {
            payment: p.id,
            doc: (chunks) => (
              <Link href={recordHref('payment', p.id)}>
                <bdi dir="ltr" className={styles.sum}>{chunks}</bdi>
              </Link>
            ),
          })}
        </p>
      ))}
      <div className={styles.letter} lang={lang} dir={lang === 'ar' ? 'rtl' : 'ltr'}>
        <p className={styles.strong}>{draft.subject[lang]}</p>
        <p>{draft.text[lang]}</p>
      </div>
      <div className={styles.actions}>
        <Button size="sm" variant="secondary" aria-label={t('named', { button: t('copy'), invoice: draft.invoice })} onClick={() => void copy()}>
          {t('copy')}
        </Button>
        <Button
          size="sm"
          variant="ghost"
          aria-label={t('named', { button: t(`showIn.${other}`), invoice: draft.invoice })}
          onClick={() => {
            setLang(other);
            setCopied(null);
          }}
        >
          {t(`showIn.${other}`)}
        </Button>
      </div>
      <p role="status" className={styles.status}>
        {copied ? t(copied) : null}
      </p>
    </li>
  );
}

/** `data.on` is the later day of a look ahead: then each draft says so too, because one of them may be read alone. */
function Drafts({ data, heading }: { data: Reminders; heading: DraftHeading }) {
  const locale = useLocale();
  return (
    <ul className={styles.drafts}>
      {data.drafts.map((d) => (
        <Draft key={d.invoice} draft={d} label={inLocale(data.label, locale)} ahead={data.on} heading={heading} />
      ))}
    </ul>
  );
}

/**
 * Payment reminder drafts of the online judge demo (WEB-062). Code fills a fixed text for each late invoice; a person reads and copies it.
 * When nothing is late at the month's end, the service may name a later day, and the card can look ahead to it. That only reads.
 * `heading` is the level of the card's title.
 */
export function ReminderCard({ heading: Heading = 'h2' }: { heading?: 'h1' | 'h2' }) {
  const sub = Heading === 'h1' ? 'h2' : 'h3';
  const t = useTranslations('practiceReminders');
  const locale = useLocale();
  const [state, setState] = useState<State>({ kind: 'loading' });
  const [look, setLook] = useState<Look>(null);
  const [again, setAgain] = useState(false); // a second try after a failure: its message and its button stay until the answer is there
  const asking = useRef<AbortController | null>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const pressed = useRef(false); // the button that was pressed last goes away with the answer
  const aheadLine = useRef<HTMLParagraphElement>(null);
  const aheadButton = useRef<HTMLButtonElement>(null);
  const load = useCallback(async () => {
    const abort = new AbortController();
    asking.current = abort;
    const answer = await readReminders(abort.signal);
    if (abort.signal.aborted) return;
    setAgain(false);
    if (answer.kind === 'signedOut') window.location.replace('/demo/');
    else setState(answer);
  }, []);
  useEffect(() => void load(), [load]);
  useEffect(() => () => asking.current?.abort(), []);
  // the list changed under the button that was pressed: the reading place goes where the change is
  useEffect(() => {
    if (look?.kind === 'shown') aheadLine.current?.focus();
    if (look?.kind === 'back') aheadButton.current?.focus();
  }, [look]);
  useEffect(() => {
    if (!pressed.current || again) return;
    pressed.current = false;
    if (!document.activeElement || document.activeElement === document.body) title.current?.focus(); // only when it was lost with the button
  }, [again, state]);

  const retry = () => {
    if (again) return;
    pressed.current = true;
    setAgain(true);
    void load();
  };
  const lookAhead = async (on: string) => {
    if (look?.kind === 'working') return;
    const abort = new AbortController();
    asking.current = abort;
    setLook({ kind: 'working' });
    const answer = await readReminders(abort.signal, on);
    if (abort.signal.aborted) return;
    if (answer.kind === 'signedOut') window.location.replace('/demo/');
    else if (answer.kind === 'notApproved') setState(answer);
    else if (answer.kind !== 'ready') setLook({ kind: 'failed', why: answer });
    else if (answer.data.drafts.length) setLook({ kind: 'shown', data: answer.data });
    else {
      // the practice company changed since the day was named (started again elsewhere): show what is true now
      pressed.current = true;
      setLook(null);
      setState({ kind: 'loading' });
      void load();
    }
  };

  const body = () => {
    if (state.kind === 'loading') {
      return (
        <p role="status" className={styles.status}>
          <Spinner decorative /> {t('loading')}
        </p>
      );
    }
    if (state.kind === 'ready') {
      const { empty, asOf, ahead } = state.data;
      if (!empty) {
        return (
          <>
            <p className={styles.strong}>{t('lateAt', { day: dayText(asOf, locale) })}</p>
            <Drafts data={state.data} heading={sub} />
          </>
        );
      }
      if (look?.kind === 'shown') {
        return (
          <>
            <p ref={aheadLine} tabIndex={-1} className={styles.strong}>
              {t('lookingAhead', { day: dayText(look.data.on!, locale) })}
            </p>
            <div className={styles.actions}>
              <Button size="sm" variant="secondary" onClick={() => setLook({ kind: 'back' })}>
                {t('backTo', { day: dayText(asOf, locale) })}
              </Button>
            </div>
            <Drafts data={look.data} heading={sub} />
          </>
        );
      }
      return (
        <div>
          <p>{empty.reason === 'none_late' ? t('none_late', { day: dayText(asOf, locale) }) : t('none_entered')}</p>
          {empty.next ? (
            <p>
              {t.rich('next', {
                invoice: empty.next.invoice,
                day: dayText(empty.next.dueDate, locale),
                doc: (chunks) => (
                  <Link href={recordHref('sales_invoice', empty.next!.invoice)}>
                    <bdi dir="ltr" className={styles.sum}>{chunks}</bdi>
                  </Link>
                ),
              })}
            </p>
          ) : null}
          {ahead ? (
            <div className={styles.actions}>
              <Button
                ref={aheadButton}
                size="sm"
                variant="secondary"
                className={styles.retry}
                aria-busy={look?.kind === 'working' || undefined} // stays enabled, so it keeps the focus
                onClick={() => void lookAhead(ahead)}
              >
                {look?.kind === 'working' ? <Spinner decorative /> : null}
                {t('seeAhead', { day: dayText(ahead, locale) })}
              </Button>
            </div>
          ) : null}
          {look?.kind === 'failed' ? (
            look.why.kind === 'busy' || look.why.kind === 'dailyLimit' ? (
              <Alert tone="warning" title={t(look.why.kind)} className={styles.retry} />
            ) : look.why.kind === 'refused' ? (
              <Alert tone="warning" title={t('refused')} className={styles.retry}>
                <p>{inLocale(look.why.message, locale)}</p>
              </Alert>
            ) : (
              <Alert tone="danger" title={t('error')} className={styles.retry}>
                <p>{t('errorText')}</p>
              </Alert>
            )
          ) : null}
        </div>
      );
    }
    if (state.kind === 'notApproved') {
      return (
        <Alert tone="info" title={t('notApproved')}>
          <Link href="/approval/">{t('toApproval')}</Link>
        </Alert>
      );
    }
    if (state.kind === 'refused') {
      return (
        <Alert tone="warning" title={t('refused')}>
          <p>{inLocale(state.message, locale)}</p>
          <Link href="/chat/">{t('back')}</Link>
        </Alert>
      );
    }
    if (state.kind === 'dailyLimit') return <Alert tone="warning" title={t('dailyLimit')} />;
    return (
      <Alert tone={state.kind === 'busy' ? 'warning' : 'danger'} title={t(state.kind === 'busy' ? 'busy' : 'error')}>
        {state.kind === 'busy' ? null : <p>{t('errorText')}</p>}
        <Button variant="secondary" size="sm" className={styles.retry} aria-busy={again || undefined} onClick={retry}>
          {again ? <Spinner decorative /> : null}
          {t('retry')}
        </Button>
      </Alert>
    );
  };

  /** What a screen reader hears when the list changes, or is about to. */
  const said = () => {
    if (again) return t('loading');
    if (state.kind !== 'ready' || !look || look.kind === 'failed') return null;
    if (look.kind === 'working') return t('loading');
    return look.kind === 'shown' ? t('nowAhead', { day: dayText(look.data.on!, locale) }) : t('nowBack', { day: dayText(state.data.asOf, locale) });
  };

  return (
    <section className={styles.panel} aria-labelledby="practice-reminders">
      <header className={styles.head}>
        <Heading id="practice-reminders" ref={title} tabIndex={-1} className={Heading === 'h1' ? styles.title : styles.heading}>
          {t('title')}
        </Heading>
        <p className={styles.intro}>{t('intro')}</p>
        <p className={styles.intro}>{t('madeUp')}</p>
      </header>
      {/* As a page of its own it says when it stands in for its content (QA-014); on the home page it is one card among others. */}
      {Heading === 'h1' && state.kind !== 'ready' ? <span hidden data-page-state={state.kind === 'loading' ? 'loading' : state.kind === 'signedOut' ? 'signed-out' : 'error'} /> : null}
      {body()}
      <VisuallyHidden role="status">{said()}</VisuallyHidden>
    </section>
  );
}

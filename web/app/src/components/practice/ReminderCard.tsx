'use client';

import Link from 'next/link';
import { useCallback, useEffect, useId, useState } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Button, Spinner } from '../../ui';
import { dayText } from '../../reports/format';
import { recordHref } from '../../records/href';
import { AskFigure } from './AskAnswer';
import type { Refusal } from './AskPort';
import { readReminders, type ReminderDraft, type Reminders } from './ReminderCardPort';
import { inLocale } from './words';
import styles from './Ask.module.css';

type State = { kind: 'loading' } | { kind: 'ready'; data: Reminders } | Refusal;

function Draft({ draft, label }: { draft: ReminderDraft; label: string }) {
  const t = useTranslations('practiceReminders');
  const locale = useLocale();
  const id = useId();
  const [lang, setLang] = useState(draft.lang); // the customer's language first
  const [copied, setCopied] = useState<'copied' | 'notCopied' | null>(null);
  const other = lang === 'ar' ? 'en' : 'ar';
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(`${draft.subject[lang]}\n\n${draft.text[lang]}`);
      setCopied('copied');
    } catch {
      setCopied('notCopied');
    }
  };
  return (
    <li className={styles.draft} aria-labelledby={id}>
      <span className={styles.label}>{label}</span>
      <h3 id={id} className={styles.answerTitle}>
        {t.rich('draft', { name: inLocale(draft.partyName, locale), invoice: draft.invoice, doc: (chunks) => <bdi dir="ltr">{chunks}</bdi> })}
      </h3>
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
                <bdi dir="ltr">{chunks}</bdi>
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
        <Button size="sm" variant="secondary" onClick={() => void copy()}>
          {t('copy')}
        </Button>
        <Button
          size="sm"
          variant="ghost"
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

/**
 * Payment reminder drafts of the online judge demo (WEB-062). Code fills a fixed text for each late invoice; a person reads and copies it.
 * `heading` is the level of the card's title.
 */
export function ReminderCard({ heading: Heading = 'h2' }: { heading?: 'h1' | 'h2' }) {
  const t = useTranslations('practiceReminders');
  const locale = useLocale();
  const [state, setState] = useState<State>({ kind: 'loading' });
  const load = useCallback(async (signal?: AbortSignal) => {
    const answer = await readReminders(signal);
    if (signal?.aborted) return;
    if (answer.kind === 'signedOut') window.location.replace('/demo/');
    else setState(answer);
  }, []);
  useEffect(() => {
    const abort = new AbortController();
    void load(abort.signal);
    return () => abort.abort();
  }, [load]);

  const body = () => {
    if (state.kind === 'loading') {
      return (
        <p role="status" className={styles.status}>
          <Spinner decorative /> {t('loading')}
        </p>
      );
    }
    if (state.kind === 'ready') {
      const { drafts, empty, asOf, label } = state.data;
      if (!empty) {
        return (
          <ul className={styles.drafts}>
            {drafts.map((d) => (
              <Draft key={d.invoice} draft={d} label={inLocale(label, locale)} />
            ))}
          </ul>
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
                    <bdi dir="ltr">{chunks}</bdi>
                  </Link>
                ),
              })}
            </p>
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
    return (
      <Alert tone="danger" title={t('error')}>
        <p>{t('errorText')}</p>
        <Button
          variant="secondary"
          size="sm"
          className={styles.retry}
          onClick={() => {
            setState({ kind: 'loading' });
            void load();
          }}
        >
          {t('retry')}
        </Button>
      </Alert>
    );
  };

  return (
    <section className={styles.panel} aria-labelledby="practice-reminders">
      <header className={styles.head}>
        <Heading id="practice-reminders" className={Heading === 'h1' ? styles.title : styles.heading}>
          {t('title')}
        </Heading>
        <p className={styles.intro}>{t('intro')}</p>
      </header>
      {body()}
    </section>
  );
}

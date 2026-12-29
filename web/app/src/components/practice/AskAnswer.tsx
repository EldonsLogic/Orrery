'use client';

import Link from 'next/link';
import { useId, useState, type Ref } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { Button, Icon } from '../../ui';
import { dayText } from '../../reports/format';
import { recordHref } from '../../records/href';
import { pageLink, type AskNear, type AskReply, type AskRequest, type AskRow, type AskValue } from './AskPort';
import { amountText } from './words';
import styles from './Ask.module.css';

const FIRST_ROWS = 4;

/** An amount, a count or a name, as the service sent it. Digits read left to right inside an Arabic line. */
export function AskFigure({ value }: { value: AskValue }) {
  const t = useTranslations('practiceAsk');
  const locale = useLocale();
  if ('text' in value) return <bdi>{value.text}</bdi>;
  if ('count' in value) return <bdi>{value.count}</bdi>;
  if ('percent' in value) return <bdi dir="ltr">{t('percent', { value: value.percent })}</bdi>;
  return (
    <bdi dir="ltr" className={styles.sum}>
      <span className={styles.currency}>{value.currency}</span> {amountText(value.amount, locale)}
    </bdi>
  );
}

/** The question of a button, in the words of the page; one about a customer or a document names it. */
export function useWording() {
  const t = useTranslations('practiceAsk');
  return ({ question, label }: AskNear) =>
    label && question === 'customer_orders' ? t('ordersOf', { name: label })
    : label && question === 'receivables' ? t('owedBy', { name: label })
    : label && question === 'record_state' ? t('stateOf', { name: label })
    : t(`questions.${question}`);
}

export function AskChoices({ near, onAsk }: { near: ReadonlyArray<AskNear>; onAsk: (r: AskRequest) => void }) {
  const wording = useWording();
  return (
    <ul className={styles.choices}>
      {near.map((n) => (
        <li key={n.question}>
          <Button variant="secondary" size="sm" className={styles.choice} onClick={() => onAsk({ question: n.question, ...(n.about ? { about: n.about } : {}) })}>
            {wording(n)}
          </Button>
        </li>
      ))}
    </ul>
  );
}

function Row({ row }: { row: AskRow }) {
  const t = useTranslations('practiceAsk');
  const locale = useLocale();
  const name = (
    <>
      {row.what} <bdi dir="ltr" className={styles.sum}>{row.ref}</bdi>
    </>
  );
  return (
    <li className={styles.row}>
      <div className={styles.rowTop}>
        <div className={styles.rowName}>
          {row.ref && row.type ? <Link href={recordHref(row.type, row.ref)} className={styles.target}>{name}</Link> : null}
          <bdi>{row.label}</bdi>
        </div>
        {row.value ? (
          <span className={styles.rowValue}>
            <AskFigure value={row.value} />
          </span>
        ) : null}
      </div>
      {row.note || row.date || row.due || row.until || row.level !== undefined ? (
        <p className={styles.quiet}>
          {row.date ? <span>{dayText(row.date, locale)}</span> : null}
          {row.due ? <span>{t('due', { day: dayText(row.due, locale) })}</span> : null}
          {row.until ? <span>{t('until', { day: dayText(row.until, locale) })}</span> : null}
          {row.level === undefined ? null : <span>{t('level', { count: String(row.level) })}</span>}
          {row.note ? <span>{row.note}</span> : null}
        </p>
      ) : null}
    </li>
  );
}

/** One answer. The visitor's words come from the page's own memory and are drawn as text; the service never sends them back. */
export function AskAnswer({ asked, reply, titleRef, heading: Heading, onAsk }: { asked: string | null; reply: AskReply; titleRef?: Ref<HTMLHeadingElement>; heading: 'h2' | 'h3'; onAsk: (r: AskRequest) => void }) {
  const t = useTranslations('practiceAsk');
  const locale = useLocale();
  const id = useId();
  const [all, setAll] = useState(false);
  const wording = useWording();
  const answer = reply.kind === 'answer' ? reply : null;
  const cannot = reply.kind === 'cannot' ? reply : null;
  const page = answer?.page ?? cannot?.page;
  const link = page ? pageLink(page) : null;
  // The state of a document is a word; an amount says that its money was asked for.
  const money = answer?.question === 'record_state' && answer.about && answer.figure && 'amount' in answer.figure ? answer.about.name : null;
  const rows = answer?.rows ?? [];
  // One row more than the first few is shown at once: a button for a single row saves nothing.
  const cut = !all && rows.length > FIRST_ROWS + 1;
  const title = answer?.title ?? cannot?.title ?? (reply.kind === 'which' ? wording({ question: reply.question }) : t(reply.kind === 'cannot' ? 'cannot' : 'unsure'));
  return (
    <article className={styles.answer} aria-labelledby={id} data-kind={reply.kind}>
      {asked ? (
        <p className={styles.quiet}>
          {t('asked')}: <bdi dir="auto" className={styles.asked}>{asked}</bdi>
        </p>
      ) : null}
      {asked && answer ? (
        <p className={styles.quiet}>
          {t('understood')}: {money ? t('openOn', { name: money }) : wording({ question: answer.question, label: answer.about?.name })}
        </p>
      ) : null}
      <Heading id={id} ref={titleRef} tabIndex={-1} className={styles.answerTitle}>
        {title}
      </Heading>
      {answer?.about ? (
        <p>
          <bdi className={styles.strong}>{answer.about.name}</bdi>
        </p>
      ) : null}
      {answer?.figure ? (
        <p className={'text' in answer.figure ? styles.name : styles.figure} data-figure="true">
          <AskFigure value={answer.figure} />
        </p>
      ) : null}
      {reply.kind === 'unsure' ? <p>{t(reply.aiLimit ? 'aiLimit' : 'unsureText')}</p> : reply.text ? <p>{reply.text}</p> : null}
      {rows.length ? (
        <>
          <ul aria-label={t('rows')}>
            {(cut ? rows.slice(0, FIRST_ROWS) : rows).map((r, i) => (
              <Row key={r.ref ?? i} row={r} />
            ))}
          </ul>
          {cut ? (
            <div>
              <Button variant="ghost" size="sm" onClick={() => setAll(true)}>
                {t('allRows', { count: rows.length })}
              </Button>
            </div>
          ) : null}
        </>
      ) : null}
      {answer ? (
        <p className={styles.how}>
          <span className={styles.strong}>{t('how')}:</span> {answer.how}
        </p>
      ) : null}
      {answer ? <p className={styles.quiet}>{t('asOf', { day: dayText(answer.period[1], locale) })}</p> : null}
      {link ? (
        <p>
          <Link href={link.href} className={`${styles.open} ${styles.target}`}>
            {t('open', { page: t(`pages.${link.name}`) })} <Icon name="pageForward" size="sm" />
          </Link>
        </p>
      ) : null}
      {reply.kind === 'which' && reply.by === 'ai' ? <p className={styles.quiet}>{t('chosenWhich')}</p> : null}
      {reply.kind === 'which' ? (
        <ul className={styles.choices}>
          {reply.options.map((o) => (
            <li key={o.about}>
              <Button variant="secondary" size="sm" className={styles.choice} onClick={() => onAsk({ question: reply.question, about: o.about })}>
                <bdi>{o.label}</bdi>
              </Button>
            </li>
          ))}
        </ul>
      ) : reply.near?.length ? (
        <div className={styles.more}>
          {answer?.by === 'ai' ? <p className={styles.quiet}>{t('chosen')}</p> : null}
          {reply.kind === 'unsure' ? null : <p className={styles.strong}>{t(answer ? 'other' : 'canAsk')}</p>}
          <AskChoices near={reply.near} onAsk={onAsk} />
        </div>
      ) : null}
    </article>
  );
}

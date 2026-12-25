'use client';

import Link from 'next/link';
import { useEffect, useRef, type ReactNode } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Button, Icon, VisuallyHidden } from '../../ui';
import { dayText } from '../../reports/format';
import type { Held, Text } from './port';
import type { Desk } from './usePractice';
import { amountText, inLocale } from './words';
import styles from './Practice.module.css';

const same = (a: Text, b: Text) => a.en === b.en && a.ar === b.ar;
// The pages whose figures an approval changes, with their names in the menu.
const MOVED = [['/home/', 'home'], ['/reports/', 'reports'], ['/departments/sales/', 'departments'], ['/records/', 'sections.records']] as const;

/**
 * What waits for a person, and the judge's decision on it. Orders the plan's own approval rules stopped come first, as
 * cards; the rest is one compact table, with the reason said once above it when it is the same for all.
 */
export function WaitingSection({ held, approved, vat, desk }: { held: ReadonlyArray<Held>; approved: number; vat: boolean; desk: Desk }) {
  const t = useTranslations('practice.waiting');
  const nav = useTranslations('shell.nav');
  const figures = useTranslations('practiceHome');
  const locale = useLocale();
  const heading = useRef<HTMLHeadingElement>(null);
  const { result, sending } = desk;
  // The pressed button is gone with its item, so the keyboard and a screen reader go on from the heading, next to the answer.
  useEffect(() => {
    if (result) heading.current?.focus();
  }, [result]);

  const rules = held.filter((h) => h.approvers.length > 0);
  const kept = held.filter((h) => h.approvers.length === 0);
  const shared = kept.every((h) => same(h.reason, kept[0]!.reason));
  const who = (h: Held) => (h.approvers.length === 0 ? t('anyone') : h.approvers.map((a) => inLocale(a, locale)).join(t('then')));
  // Everybody the judge stands in for here, in the plan's own names for them.
  const everybody = [...new Set(rules.flatMap((h) => h.approvers.map((a) => inLocale(a, locale))))];
  const name = (h: Held) => `${inLocale(h.label, locale)} ${h.id}`;
  // Documents that belong together are named beside each other while both wait. A payment is approved after its invoice.
  const isPayment = (h: Held) => h.kind.startsWith('payment');
  const invoiceOf = (h: Held) => (isPayment(h) ? held.find((x) => x.id === h.against) : undefined);
  const whole = (h: Held) => name(h).replace(/-/g, '\u2011'); // a number in a sentence is not broken at its hyphen
  // A name from the plan inside a sentence keeps its own direction.
  const apart = (value: string) => (<bdi key="name">{value}</bdi>) as unknown as string; // t.rich draws it where the name goes
  const beside = (h: Held): ReactNode => {
    const above = held.find((x) => x.id === h.against);
    if (above) return t.rich(isPayment(h) ? 'first' : 'orderToo', { item: apart(whole(above)) });
    const below = held.find((x) => x.against === h.id && !isPayment(x));
    return below ? t.rich('invoiceToo', { item: apart(whole(below)) }) : null;
  };
  const together = (h: Held) => (beside(h) ? <span id={`beside-${h.id}`} className={styles.linked}>{beside(h)}</span> : null);
  const facts = (h: Held) => (
    <>
      <div>
        <dt>{t('reason')}</dt>
        <dd>{inLocale(h.reason, locale)}</dd>
      </div>
      <div>
        <dt>{t('approver')}</dt>
        <dd>{who(h)}</dd>
      </div>
    </>
  );
  const sum = (h: Held) => (
    <bdi dir="ltr">
      <span className={styles.currency}>{h.currency}</span> {amountText(h.amount, locale)}
    </bdi>
  );
  const approve = (h: Held, size: 'sm' | 'md' = 'sm') => (
    <Button
      variant="secondary"
      size={size}
      loading={sending.length === 1 && sending[0] === h.id}
      disabled={sending.length > 0 || !!invoiceOf(h)}
      aria-describedby={beside(h) ? `beside-${h.id}` : undefined}
      aria-label={t('approveItem', { item: name(h) })}
      onClick={() => desk.approve([h])}
    >
      {t('approve')}
    </Button>
  );
  const said = (): ReactNode => {
    if (!result) return null;
    if (result.kind === 'approved') {
      const what = result.items.length === 1 ? t.rich('said.one', { item: apart(whole(result.items[0]!)) }) : t('said.many', { count: result.items.length });
      return <Alert role="presentation" tone="success" icon={<Icon name="statusDone" />} title={what}>{t('said.left', { count: held.length })}</Alert>;
    }
    if (result.kind === 'refused') {
      return (
        <Alert role="presentation" tone="warning" title={t('said.not')}>
          {inLocale(result.message, locale)}
        </Alert>
      );
    }
    const unknown = result.kind === 'unknown';
    return (
      <Alert role="presentation" tone="warning" title={t(unknown ? 'said.unknown' : 'said.unconfirmed')}>
        <p>{t(unknown ? 'said.unknownText' : 'said.failed')}</p>
        <Button variant="secondary" size="sm" className={styles.retry} disabled={sending.length > 0} onClick={desk.refresh}>
          {t('said.refresh')}
        </Button>
      </Alert>
    );
  };
  return (
    // A held Enter is one press: its repeats would approve again an item that is still listed when the button comes back.
    <section
      className={styles.section}
      aria-labelledby="practice-waiting"
      onKeyDown={(e) => {
        if (e.repeat && e.key === 'Enter') e.preventDefault();
      }}
    >
      <div className={styles.sectionHead}>
        <h2 id="practice-waiting" ref={heading} tabIndex={-1} className={styles.heading}>
          {t('title')}
        </h2>
      </div>
      <div role="status">{said()}</div>
      {held.length > 0 ? <p className={styles.quiet}>{`${t('intro', { count: held.length })}${vat ? ` ${figures('approvals.vat')}` : ''}`}</p> : result?.kind === 'approved' ? null : <p className={styles.quiet}>{t('empty')}</p>}
      {approved === 0 ? null : (
        <p>
          {t('approved', { count: approved })} {t('moved')}{' '}
          {MOVED.map(([href, name], i) => (
            <span key={href}>
              {i > 0 ? ' · ' : null}
              <Link href={href} className={styles.inlineLink}>
                {nav(name)}
              </Link>
            </span>
          ))}
        </p>
      )}
      {held.length === 0 ? null : (
        <div className={styles.decide}>
          <p className={styles.note}>
            {everybody.length > 0 ? t.rich('decide', { who: apart(new Intl.ListFormat(locale, { type: 'conjunction' }).format(everybody)) }) : t('decideAny')} {t('only')}
          </p>
          <Button loading={sending.length > 1} disabled={sending.length > 0} onClick={() => desk.approve(held)}>
            {t('approveAll')}
          </Button>
        </div>
      )}
      {rules.length === 0 ? null : (
        <div className={styles.stack}>
          <h3 className={styles.subheading}>{t('rules')}</h3>
          <ul className={styles.cards} data-group="rules">
            {rules.map((h) => (
              <li key={h.id} className={styles.card}>
                <div className={styles.cardTop}>
                  <p className={styles.kind}>
                    {inLocale(h.label, locale)} <bdi dir="ltr" className={styles.quiet}>{h.id}</bdi>
                  </p>
                  <p className={styles.sum}>{sum(h)}</p>
                </div>
                <p>
                  <bdi>{inLocale(h.partyName, locale)}</bdi>
                </p>
                <p className={styles.quiet}>{dayText(h.date, locale)}</p>
                {together(h)}
                <dl className={styles.facts}>{facts(h)}</dl>
                <div className={styles.cardGo}>{approve(h, 'md')}</div>
              </li>
            ))}
          </ul>
        </div>
      )}
      {kept.length === 0 ? null : (
        <div className={styles.stack}>
          <h3 className={styles.subheading}>{t('postings')}</h3>
          {shared ? (
            <dl className={styles.shared} data-shared="true">
              {facts(kept[0]!)}
            </dl>
          ) : null}
          {/* Roles written out, as in the month's table: a phone lays each row out as short lines (CSS). */}
          <table role="table" className={`${styles.table} ${styles.entries}`} data-group="postings">
            <caption>
              <VisuallyHidden>{t('postings')}</VisuallyHidden>
            </caption>
            <thead role="rowgroup">
              <tr role="row">
                <th role="columnheader" scope="col">{t('document')}</th>
                <th role="columnheader" scope="col">{t('party')}</th>
                <th role="columnheader" scope="col">{t('date')}</th>
                <th role="columnheader" scope="col" className={styles.amount}>{t('amount')}</th>
                {shared ? null : <th role="columnheader" scope="col">{t('reason')}</th>}
                <th role="columnheader" scope="col">
                  <VisuallyHidden>{t('decision')}</VisuallyHidden>
                </th>
              </tr>
            </thead>
            <tbody role="rowgroup">
              {kept.map((h) => (
                <tr role="row" key={h.id}>
                  <th role="rowheader" scope="row">
                    {inLocale(h.label, locale)} <bdi dir="ltr" className={`${styles.quiet} ${styles.ref}`}>{h.id}</bdi>
                    {together(h)}
                  </th>
                  <td role="cell" className={styles.party}>
                    <bdi>{inLocale(h.partyName, locale)}</bdi>
                  </td>
                  <td role="cell" className={styles.date}>{dayText(h.date, locale)}</td>
                  <td role="cell" className={styles.amount}>{sum(h)}</td>
                  {shared ? null : (
                    <td role="cell" className={styles.why}>
                      <bdi>{inLocale(h.reason, locale)}</bdi> <span className={styles.quiet}>{t('approver')}: <bdi>{who(h)}</bdi></span>
                    </td>
                  )}
                  <td role="cell" className={styles.act}>{approve(h)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

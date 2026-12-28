'use client';

import Link from 'next/link';
import { useState } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { Button, Select } from '../../ui';
import { PracticeStates } from '../practice/PracticeStates';
import { usePractice } from '../practice/usePractice';
import { amountText, inLocale } from '../practice/words';
import { CompanyLine } from '../practice/CompanyLine';
import practice from '../practice/Practice.module.css';
import styles from './Samples.module.css';

/** What waits for the judge in the practice company (WEB-062), from the same answer as the approvals page. No new figure. */
export function Notifications() {
  const t = useTranslations('demoNotifications');
  const waiting = useTranslations('practice.waiting');
  const locale = useLocale();
  const { answer, retry } = usePractice();
  const [kind, setKind] = useState('');
  const [pressed, setPressed] = useState(false); // then the button stays while the list is read again, and keeps the focus
  const data = answer?.kind === 'ready' ? answer.data : null;
  const held = data?.held ?? [];
  const kinds = [...new Map(held.map((h) => [h.kind, inLocale(h.label, locale)]))];
  // A kind with nothing left in it after "Check again" shows everything.
  const chosen = kinds.some(([k]) => k === kind) ? kind : '';

  return (
    <div className={practice.page}>
      <header className={practice.head}>
        <h1 className={practice.title}>{t('title')}</h1>
        <p className={practice.intro}>{t('intro')}</p>
      </header>
      {data ? <CompanyLine company={data.notices.company} /> : null}
      <div className={practice.stack}>
        <div role="status">
          {data ? (
            <>
              <p className={practice.result}>{held.length > 0 ? t('count', { count: held.length }) : waiting('empty')}</p>
              {data.approved.length > 0 ? <p>{waiting('approved', { count: data.approved.length })}</p> : null}
            </>
          ) : null}
        </div>
        {data || pressed ? (
          <>
            <p className={practice.quiet}>{t('read')}</p>
            <div>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => {
                  setPressed(true);
                  retry();
                }}
              >
                {t('again')}
              </Button>
            </div>
          </>
        ) : null}
      </div>
      {data ? (
        <>
          {held.length > 0 ? (
            <>
              <div className={practice.stack}>
                <Select label={t('filter')} className={styles.choose} value={chosen} onChange={(e) => setKind(e.target.value)}>
                  <option value="">{t('all')}</option>
                  {kinds.map(([k, label]) => (
                    <option key={k} value={k}>
                      {label}
                    </option>
                  ))}
                </Select>
                <p>
                  <Link href="/approvals/" className={practice.inlineLink}>
                    {t('open')}
                  </Link>
                </p>
              </div>
              <ul className={practice.cards}>
                {held
                  .filter((h) => chosen === '' || h.kind === chosen)
                  .map((h) => (
                    <li key={h.id} className={practice.card}>
                      <p className={practice.kind}>{t('item', { item: `${inLocale(h.label, locale)} \u2068${h.id}\u2069` })}</p>
                      <p>
                        <bdi>{inLocale(h.partyName, locale)}</bdi>
                      </p>
                      <p className={practice.sum}>
                        <bdi dir="ltr">
                          <span className={practice.currency}>{h.currency}</span> {amountText(h.amount, locale)}
                        </bdi>
                      </p>
                      <p className={practice.quiet}>{inLocale(h.reason, locale)}</p>
                    </li>
                  ))}
              </ul>
            </>
          ) : null}
        </>
      ) : (
        <PracticeStates answer={answer?.kind === 'ready' ? null : answer} retry={retry} />
      )}
    </div>
  );
}

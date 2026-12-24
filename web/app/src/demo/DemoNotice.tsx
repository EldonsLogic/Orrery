'use client';

import { useTranslations } from 'next-intl';
import auth from '../components/auth/Auth.module.css';

/** What a judge's words are for, as labelled points (ADR-0141 item 11). `agree` adds what opening the demo means. */
export function DemoNotice({ agree = false }: { agree?: boolean }) {
  const t = useTranslations('demo');
  return (
    <dl className={auth.facts}>
      {(['type', 'keep', 'ai'] as const).map((point) => (
        <div key={point}>
          <dt>{t(`notice.${point}.label`)}</dt>
          <dd>{t(`notice.${point}.text`)}</dd>
        </div>
      ))}
      {agree ? (
        <div>
          <dt>{t('notice.yes.label')}</dt>
          <dd>{t('signIn.agree')}</dd>
        </div>
      ) : null}
    </dl>
  );
}

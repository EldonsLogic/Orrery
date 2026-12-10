'use client';

import { useTranslations } from 'next-intl';
import { plainText, textLang } from '../chat/text';
import { Alert, Badge, Button, Card, type BadgeTone } from '../ui';
import type { UpdatesState } from './client';
import { PARAMS, type Notification } from './wire';
import styles from './UpdatesView.module.css';

const TONE: Record<Notification['severity'], BadgeTone> = { info: 'neutral', attention: 'warning', urgent: 'danger' };

/** The notification list. Params come from tools and customers: each is an isolated text child, never HTML. */
export function UpdatesView({ state, onRetry }: { state: UpdatesState; onRetry: () => void }) {
  const t = useTranslations('notifications');
  return (
    <section className={styles.root} aria-labelledby="updates-title">
      <h2 id="updates-title" className={styles.title}>
        {t('title')}
      </h2>
      {state.status === 'error' || state.status === 'closed' ? (
        <Alert tone={state.status === 'error' ? 'warning' : 'info'}>
          <p className={styles.notice}>{t(state.status === 'error' ? 'error' : 'paused')}</p>
          <Button variant="secondary" size="sm" onClick={onRetry}>
            {t('retry')}
          </Button>
        </Alert>
      ) : null}
      {state.items.length === 0 ? (
        <p className={styles.muted} role="status">
          {t(state.status === 'connecting' ? 'connecting' : 'empty')}
        </p>
      ) : (
        <ul className={styles.list} aria-live="polite" aria-relevant="additions">
          {state.items.map((item) => (
            <li key={item.id}>
              <Card className={styles.item}>
                <div className={styles.head}>
                  <span>{t(`titles.${item.surface}.${item.kind}`)}</span>
                  <Badge tone={TONE[item.severity]}>{t(`severity.${item.severity}`)}</Badge>
                </div>
                {PARAMS.map((key) => {
                  const text = plainText(item.params[key] ?? '');
                  return text ? (
                    <div key={key} className={styles.param}>
                      <span className={styles.muted}>{t(`params.${key}`)}</span>
                      <bdi lang={textLang(text)}>{text}</bdi>
                    </div>
                  ) : null;
                })}
              </Card>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

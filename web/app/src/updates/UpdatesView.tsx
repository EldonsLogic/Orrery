'use client';

import { useId, useRef, useState } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { plainText, textLang } from '../chat/text';
import type { Locale } from '../i18n';
import { formatNumber, type NumberingSystem } from '../lib/format';
import { Alert, Badge, Button, Card, VisuallyHidden, type BadgeTone } from '../ui';
import type { UpdatesState } from './client';
import { PARAMS, type Notification } from './wire';
import styles from './UpdatesView.module.css';

const TONE: Record<Notification['severity'], BadgeTone> = { info: 'neutral', attention: 'warning', urgent: 'danger' };

// Direction marks and line separators, which `plainText` keeps; the server drops them too.
const MARKS = /[\u061c\u200e\u200f\u2028\u2029]/g;
const WHOLE_NUMBER = /^\d{1,15}$/;

type Props = {
  state: UpdatesState;
  onRetry: () => void;
  read?: ReadonlySet<Notification>;
  onMarkRead?: () => void;
  numberingSystem?: NumberingSystem;
};

const NONE: ReadonlySet<Notification> = new Set();
export const unreadCount = (items: Notification[], read: ReadonlySet<Notification>) => items.filter((i) => !read.has(i)).length;

/** The notification list. Params come from tools and customers: each is an isolated text child, never HTML. */
export function UpdatesView({ state, onRetry, read = NONE, onMarkRead, numberingSystem = 'latn' }: Props) {
  const t = useTranslations('notifications');
  const locale = useLocale() as Locale;
  const titleId = useId();
  const titleRef = useRef<HTMLHeadingElement>(null);
  const newest = state.items[0];
  const [announced, setAnnounced] = useState(false);
  const unread = unreadCount(state.items, read);
  const markAllRead = () => {
    onMarkRead?.();
    setAnnounced(true);
    // The button unmounts with the count, so keep focus on the list heading (WCAG 2.4.3).
    titleRef.current?.focus();
  };
  const display = (key: (typeof PARAMS)[number], raw: string) => {
    const text = plainText(raw).replace(MARKS, '');
    return key === 'count' && WHOLE_NUMBER.test(text) ? formatNumber(locale, Number(text), numberingSystem) : text;
  };
  return (
    <section className={styles.root} aria-labelledby={titleId}>
      <div className={styles.titleRow}>
        <h2 id={titleId} ref={titleRef} tabIndex={-1} className={styles.title}>
          {t('title')}
        </h2>
        {unread > 0 ? (
          <>
            <Badge tone="neutral" data-testid="unread-count">
              {t('unread', { count: unread, n: formatNumber(locale, unread, numberingSystem) })}
            </Badge>
            <Button variant="secondary" size="sm" onClick={markAllRead}>
              {t('markRead')}
            </Button>
          </>
        ) : null}
      </div>
      {/* Always mounted, so the first item is announced too. Only the title is read, not the whole card. After mark all as read it says so. */}
      <VisuallyHidden role="status">
        {announced && unread === 0 ? (
          <span key="all-read">{t('allRead')}</span>
        ) : newest ? (
          <span key={newest.id}>{t('announce', { title: t(`titles.${newest.surface}.${newest.kind}`) })}</span>
        ) : null}
      </VisuallyHidden>
      {state.status === 'denied' ? <Alert tone="warning">{t('denied')}</Alert> : null}
      {state.status === 'error' || state.status === 'closed' ? (
        <Alert tone={state.status === 'error' ? 'warning' : 'info'}>
          <p className={styles.notice}>{t(state.status === 'error' ? 'error' : 'paused')}</p>
          <Button variant="secondary" size="sm" onClick={onRetry}>
            {t('retry')}
          </Button>
        </Alert>
      ) : null}
      {state.status === 'denied' ? null : state.items.length === 0 ? (
        <p className={styles.muted}>{t(state.status === 'connecting' ? 'connecting' : 'empty')}</p>
      ) : (
        <ul className={styles.list}>
          {state.items.map((item) => (
            <li key={item.id}>
              <Card className={styles.item}>
                <div className={styles.head}>
                  <span>{t(`titles.${item.surface}.${item.kind}`)}</span>
                  <Badge tone={TONE[item.severity]}>{t(`severity.${item.severity}`)}</Badge>
                </div>
                {PARAMS.map((key) => {
                  const text = display(key, item.params[key] ?? '');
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

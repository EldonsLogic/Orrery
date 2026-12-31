'use client';

// Host side of the email screens: the caller comes from the session claims; access is the marketing module's roles.
import { useLocale, useTranslations } from 'next-intl';
import Link from 'next/link';
import { callerOf } from '../../lib/session';
import { useOpens, useSession } from '../shell/SessionProvider';
import { Alert, Spinner } from '../../ui';
import { SectionTabs } from '../marketing/MarketingViews';
import { Builder } from './Builder';
import { EmailPreview } from './EmailPreview';
import { templates, type Lang, type Template } from './fixture';
import page from '../crm/Crm.module.css';
import styles from './EmailBuilder.module.css';

export function EmailLibrary({ allowed, rows }: { allowed: boolean; rows: readonly Template[] }) {
  const t = useTranslations('emailBuilder');
  const locale = useLocale() as Lang;
  if (!allowed) return <Denied />;
  return (
    <div className={page.page}>
      <SectionTabs current="email" />
      <header className={page.head}>
        <h1 className={page.title}>{t('library.title')}</h1>
        <p className={page.muted}>{t('sampleNotice')}</p>
      </header>
      {rows.length === 0 ? <p className={page.muted}>{t('library.empty')}</p> : (
        <ul className={styles.gallery}>
          {rows.map((tpl) => {
            const v = tpl.variants.find((x) => x.locale === locale) ?? tpl.variants[0]!;
            return (
              <li key={tpl.id} className={styles.tile}>
                {/* A picture of the email; the link below is the accessible way in. */}
                <div className={styles.thumb} aria-hidden="true" inert>
                  <EmailPreview variant={v} device="phone" label="" />
                </div>
                <Link href={`/marketing/email/${tpl.id}/`} className={styles.tileLink}>
                  <bdi>{tpl.labels[locale]}</bdi>
                </Link>
                <p className={page.muted}><bdi>{v.subject}</bdi></p>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

export function Denied() {
  const t = useTranslations('emailBuilder');
  return (
    <div className={page.page}>
      <h1 className={page.title}>{t('library.title')}</h1>
      <Alert tone="warning"><span hidden data-page-state="error" />{t('denied')}</Alert>
    </div>
  );
}

export function EmailScreen({ id }: { id?: string }) {
  const { session } = useSession();
  const opens = useOpens();
  const t = useTranslations('emailBuilder');
  if (session.status !== 'ready') return <Spinner label={t('loading')} />;
  const { roleIds } = callerOf(session.claims);
  const allowed = opens('/marketing/email/');
  if (id === undefined) return <EmailLibrary allowed={allowed} rows={templates} />;
  const template = templates.find((x) => x.id === id);
  if (!allowed || !template) return <Denied />;
  return (
    <div className={page.page}>
      <Link href="/marketing/email/" className={page.link}>{t('library.back')}</Link>
      <p className={page.muted}>{t('sampleNotice')}</p>
      {/* Keyed so another template or workspace starts from a clean state. */}
      <Builder key={`${session.claims.tenantId}:${template.id}`} initial={template} userName={session.displayName} roleIds={roleIds} />
    </div>
  );
}

'use client';

import Link from 'next/link';
import { useLocale, useTranslations } from 'next-intl';
import { menuFor, waitsForLimit } from '../../access/pages';
import { Alert, Icon } from '../../ui';
import home from '../home/Home.module.css';
import { LoadingMark } from '../marks/LoadingMark';
import { PlanFailed, WhoGivesAccess } from './PageGate';
import { useSession } from './SessionProvider';
import { ICONS } from './SideNav';
import styles from './Access.module.css';

/** The start page of everybody without the company overview (WEB-011): what their roles open, from the same table as the menu. */
export function RoleStart({ company }: { company: string }) {
  const t = useTranslations('shell');
  const greeting = useTranslations('home');
  const locale = useLocale();
  const { session, access } = useSession();
  if (session.status !== 'ready') return null;
  const { roles } = session.claims;
  const sections = menuFor(access.plan, roles, locale)
    .map((s) => ({ ...s, items: s.items.filter((i) => i.id !== 'home') }))
    .filter((s) => s.items.length > 0);
  return (
    <section aria-labelledby="home-title" className={home.home}>
      <header className={`${home.hero} ${home.header}`}>
        {company ? <p className={home.eyebrow}><bdi>{company}</bdi></p> : null}
        <h1 id="home-title" className={home.title}>{session.displayName ? greeting('greeting', { name: session.displayName }) : t('group.welcome')}</h1>
        {sections.length > 0 ? <p className={styles.intro}>{t(access.plan === 'first_owner' ? 'access.noPlan.start' : 'home.intro')}</p> : null}
      </header>
      {access.status === 'loading' ? (
        <><span hidden data-page-state="loading" /><LoadingMark label={t('access.loading')} /></>
      ) : access.status === 'failed' ? (
        <PlanFailed />
      ) : sections.length === 0 ? (
        <Alert tone="info" title={t('home.emptyTitle')}><div className={styles.words}>{access.status === 'none' ? <p>{t('access.noPlan.wait')}</p> : <><p>{t('home.emptyBody')}</p><WhoGivesAccess /></>}</div></Alert>
      ) : waitsForLimit(access.plan, roles) ? (
        <Alert tone="info"><div className={styles.words}><WhoGivesAccess /></div></Alert>
      ) : null}
      {sections.map((s) => (
        // No landmark of its own: the menu beside it has one with the same name.
        <div key={s.id}>
          <h2 className={home.sectionTitle}>{t(`nav.sections.${s.id}`)}</h2>
          <ul role="list" className={styles.tiles}>
            {s.items.map((i) => (
              <li key={i.id}>
                <Link href={i.href} className={styles.tile}>
                  <Icon name={ICONS[i.id] ?? 'file'} size="md" className={styles.tileIcon} />
                  <span>{i.label ?? t(`nav.${i.id as 'chat'}`)}</span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}

'use client';

import type { ReactNode } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useTranslations } from 'next-intl';
import { Alert, Badge, Icon, Mark, type IconName } from '../../ui';
import { canSeeAudit, canSeeGrants, can } from '../../console/access';
import { listComma } from '../../lib/format';
import { useSettings } from '../Providers';
import { GrantBanner } from './GrantBanner';
import { useConsole } from './ConsoleProvider';
import styles from './Console.module.css';
import shellStyles from '../shell/Shell.module.css';

const trim = (p: string) => p.replace(/\/+$/, '');
/** The console home matches only itself; every other section also matches its sub-pages. */
export const isCurrentConsolePath = (href: string, pathname: string): boolean => {
  const h = trim(href);
  const p = trim(pathname);
  if (!p) return false;
  return h === '/console' ? p === h : p === h || p.startsWith(`${h}/`);
};

/** The strip that marks the staff realm. `shown`: a visitor of the online judge demo sees it, whom "customers never see this" would puzzle. */
function Realm({ shown = false }: { shown?: boolean }) {
  const t = useTranslations('console.realm');
  return (
    <div className={styles.realm}>
      <Icon name="lock" />
      <strong className={styles.realmLabel}>{t('label')}</strong>
      <span className={styles.realmNote}>{t(shown ? 'demoNote' : 'note')}</span>
    </div>
  );
}

/** A console page inside another frame, which has the navigation and the main landmark (the online judge demo, WEB-062). */
export function StaffFrame({ children }: { children: ReactNode }) {
  return (
    <div className={styles.inside} data-realm="staff">
      <Realm shown />
      <div className={styles.main}>
        <GrantBanner />
        {children}
      </div>
    </div>
  );
}

/**
 * Staff back office frame (WEB-029 design): a solid staff-realm strip on every page, denied or not, so a team member never
 * mistakes it for a tenant view; one main landmark, role-filtered navigation, the grant banner. A denied session sees the
 * reason only.
 */
export function ConsoleShell({ children }: { children: ReactNode }) {
  const t = useTranslations('console');
  const tShell = useTranslations('shell');
  const { session } = useConsole();
  const { locale, setLocale } = useSettings();
  const pathname = usePathname() ?? '';

  if (session.status !== 'ready') {
    return (
      <div className={styles.root} data-realm="staff">
        <Realm />
        <main id="main" tabIndex={-1} className={styles.main}>
          <Alert tone="danger" title={t('denied.title')}>
            <span hidden data-page-state="error" />
            <p>{t(`denied.reason.${session.reason}`)}</p>
          </Alert>
        </main>
      </div>
    );
  }
  const roles = session.roles;
  const links = [
    can(roles, 'tenants.view') ? { href: '/console/', key: 'tenants', icon: 'users' } : null,
    canSeeGrants(roles) ? { href: '/console/grants/', key: 'grants', icon: 'lock' } : null,
    can(roles, 'factory.view') ? { href: '/console/components/', key: 'components', icon: 'package' } : null,
    can(roles, 'packs.view') ? { href: '/console/packs/', key: 'packs', icon: 'upload' } : null,
    canSeeAudit(roles) ? { href: '/console/audit/', key: 'audit', icon: 'history' } : null,
  ].filter((x): x is { href: string; key: string; icon: IconName } => x !== null);

  return (
    <div className={styles.root} data-realm="staff">
      <a href="#main" className={shellStyles.skip}>
        {tShell('skip')}
      </a>
      <Realm />
      <header className={styles.topBar}>
        <span className={styles.brand}>
          <Mark size={20} />
          <strong>{t('title')}</strong>
        </span>
        <div className={styles.sessionMeta}>
          <Badge tone="success" icon={<Icon name="statusDone" />}>
            {t('session.mfa')}
          </Badge>
          <span className={styles.meta}>
            {t('session.roles')}: {roles.map((r) => t(`roles.${r}`)).join(listComma(locale))}
          </span>
          <span className={styles.meta}>
            {t('session.version')} <bdi dir="ltr">{session.sessionVersion}</bdi>
          </span>
        </div>
        <label className={styles.lang}>
          <span className={styles.langLabel}>{t('language')}</span>
          <select className={styles.langSelect} value={locale} onChange={(e) => setLocale(e.target.value === 'ar' ? 'ar' : 'en')}>
            <option value="en">{t('languageName.en')}</option>
            <option value="ar">{t('languageName.ar')}</option>
          </select>
        </label>
      </header>
      <div className={styles.frame}>
        <nav aria-label={t('nav.label')} className={styles.nav}>
          {links.map((l) => (
            <Link key={l.key} href={l.href} className={styles.navLink} aria-current={isCurrentConsolePath(l.href, pathname) ? 'page' : undefined}>
              <Icon name={l.icon} />
              <span>{t(`nav.${l.key}`)}</span>
            </Link>
          ))}
        </nav>
        <main id="main" tabIndex={-1} className={styles.main}>
          <GrantBanner />
          {children}
        </main>
      </div>
    </div>
  );
}

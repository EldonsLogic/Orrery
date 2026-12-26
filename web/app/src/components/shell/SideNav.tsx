'use client';

import { useLocale, useTranslations } from 'next-intl';
import { usePathname } from 'next/navigation';
import Link from 'next/link';
import { useSyncExternalStore } from 'react';
import { Icon, Mark, type IconName } from '../../ui';
import { buildNav, isCurrent, screenLinks, type NavItem } from '../../lib/navigation';
import { fixtureHomes } from '../../departments/fixture';
import { fixtureDefinitions } from '../../reports/fixture';
import { BUILD_STAGES, stageProgress } from '../../lib/buildProgress';
import { callerOf, type SessionClaims } from '../../lib/session';
import { liveServices } from '../../lib/live';
import { canDecideBlueprint, canViewBlueprint } from '../../blueprint/access';
import { canEditBranding } from '../../settings/branding/access';
import { canEditDocumentTemplates } from '../../settings/documents/access';
import { fixtureBlueprint } from '../../blueprint/fixture';
import { fixtureData } from '../../records/fixture/rows';
import { maySee as maySeeCrm } from '../crm/fixture';
import { maySee as maySeeInbox } from '../inbox/fixture';
import { maySee as maySeeMarketing } from '../marketing/fixture';
import { maySee as maySeePayroll } from '../payroll/access';
import { maySee as maySeeManufacturing } from '../manufacturing/fixture';
import { projectsFixture } from '../projects/fixture';
import { visibleViews } from '../projects/logic';
import styles from './Shell.module.css';

// Icons through the one Icon component (placeholder set until the brand icon set exists); the label carries the meaning.
const ICONS: Readonly<Record<string, IconName>> = {
  home: 'home',
  chat: 'chat',
  blueprint: 'workflow',
  approval: 'statusDone',
  branding: 'palette',
  customer: 'users',
  item: 'package',
  sales_order: 'cart',
  sales_invoice: 'receipt',
  departments: 'departments',
  reports: 'chart',
  crm: 'users',
  inbox: 'empty',
  marketing: 'upload',
  projects: 'statusDone',
  manufacturing: 'package',
  payroll: 'receipt',
};

/** The short rail of Shell.module.css, where the drawn tooltips are off: the links then name themselves on hover. */
const SHORT_RAIL = '(min-width: 48rem) and (max-width: 63.9375rem) and (max-height: 60rem)';
const watchShortRail = (changed: () => void) => {
  const query = window.matchMedia?.(SHORT_RAIL);
  query?.addEventListener('change', changed);
  return () => query?.removeEventListener('change', changed);
};

export function SideNav({ claims, buildState, onNavigate }: { claims: SessionClaims; buildState?: string; onNavigate: () => void }) {
  const t = useTranslations('shell.nav');
  const tp = useTranslations('marks.progress');
  const locale = useLocale();
  const pathname = usePathname() ?? '';
  const caller = callerOf(claims);
  const shortRail = useSyncExternalStore(watchShortRail, () => window.matchMedia?.(SHORT_RAIL).matches ?? false, () => false);
  const sections = buildNav(fixtureData, caller, locale, { home: t('home') }).map((s) => {
    if (s.id !== 'workspace') return s;
    const extra: NavItem[] = [
      { id: 'chat', label: t('chat'), href: '/chat/' },
      ...screenLinks(fixtureHomes, fixtureDefinitions, caller, { departments: t('departments'), reports: t('reports') }),
    ];
    if (maySeeCrm(caller.roleIds)) extra.push({ id: 'crm', label: t('crm'), href: '/crm/' });
    if (maySeeInbox(caller.roleIds)) extra.push({ id: 'inbox', label: t('inbox'), href: '/inbox/' });
    if (maySeeMarketing(caller.roleIds)) extra.push({ id: 'marketing', label: t('marketing'), href: '/marketing/' });
    if (visibleViews(projectsFixture.views, caller.roleIds).length > 0) extra.push({ id: 'projects', label: t('projects'), href: '/projects/' });
    if (maySeeManufacturing(caller.roleIds)) extra.push({ id: 'manufacturing', label: t('manufacturing'), href: '/manufacturing/' });
    if (maySeePayroll(caller.roleIds)) extra.push({ id: 'payroll', label: t('payroll'), href: '/payroll/' });
    if (canViewBlueprint(fixtureBlueprint, caller)) extra.push({ id: 'blueprint', label: t('blueprint'), href: '/blueprint/' });
    // the decision screen exists only against the local demo host (WEB-062); fixture builds keep the link back
    if (liveServices() && canDecideBlueprint(fixtureBlueprint, caller)) extra.push({ id: 'approval', label: t('approval'), href: '/approval/' });
    if (canEditBranding(fixtureBlueprint, caller)) extra.push({ id: 'branding', label: t('branding'), href: '/settings/branding/' });
    if (canEditDocumentTemplates(fixtureBlueprint, caller)) extra.push({ id: 'documents', label: t('documents'), href: '/settings/documents/' });
    return { ...s, items: [...s.items, ...extra] };
  });
  const hasRecords = sections.some((s) => s.id === 'records');
  // The plan status: the current build stage, or "Live" once every stage is done.
  const step = stageProgress(buildState);
  const live = step >= BUILD_STAGES.length;
  const stage = BUILD_STAGES[Math.min(step, BUILD_STAGES.length - 1)]!;
  return (
    <nav aria-label={t('label')} className={styles.nav}>
      {sections.map((s) => (
        <section key={s.id} aria-labelledby={`nav-${s.id}`} className={styles.navSection}>
          <h2 id={`nav-${s.id}`} className={styles.navHeading}>
            {t(`sections.${s.id}`)}
          </h2>
          <ul className={styles.navList}>
            {s.items.map((i) => {
              const current = isCurrent(i, pathname);
              return (
                <li key={i.id}>
                  {/* data-label feeds the rail tooltip (CSS, hidden from assistive technology); the span is the accessible name. */}
                  <Link href={i.href} className={styles.navLink} data-label={i.label} title={shortRail ? i.label : undefined} aria-current={current ? 'page' : undefined} onClick={onNavigate}>
                    <Icon name={ICONS[i.id] ?? 'file'} size="md" className={styles.navIcon} />
                    <span className={styles.navText}>{i.label}</span>
                  </Link>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
      {hasRecords ? null : <p className={styles.navEmpty}>{t('empty')}</p>}
      {buildState ? (
        <div className={styles.navFooter}>
          <Mark upper="solid" lower={live ? 'solid' : 'outline'} size={20} />
          <span className={styles.navFooterText}>
            <span className={styles.navFooterLabel}>{tp('title')}</span>
            <span>{tp(`stage.${stage}`)}</span>
          </span>
        </div>
      ) : null}
    </nav>
  );
}

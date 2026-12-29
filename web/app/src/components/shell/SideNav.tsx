'use client';

import { useEffect, useRef, useSyncExternalStore } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { usePathname } from 'next/navigation';
import Link from 'next/link';
import { Icon, Mark, type IconName } from '../../ui';
import { buildNav, isCurrent, screenLinks, type NavItem } from '../../lib/navigation';
import { fixtureHomes } from '../../departments/fixture';
import { fixtureDefinitions } from '../../reports/fixture';
import { BUILD_STAGES, stageProgress } from '../../lib/buildProgress';
import { callerOf, type SessionClaims } from '../../lib/session';
import { liveServices, onlineDemo } from '../../lib/live';
import { DEMO_GROUPS, DEMO_PAGES, demoPageOf } from '../../lib/demoPages';
import { canDecideBlueprint, canViewBlueprint } from '../../blueprint/access';
import { canEditBranding } from '../../settings/branding/access';
import { canEditDocumentTemplates } from '../../settings/documents/access';
import { canManageUsers } from '../../settings/users/access';
import { membersLive } from '../../settings/users/httpPort';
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
  onboarding: 'statusDone',
  console: 'lock',
  practice: 'workflow',
  records: 'file',
  approvals: 'statusWaiting',
  reminders: 'receipt',
  ask: 'chat',
  accountant: 'receipt',
  tools: 'settings',
  search: 'search',
  notifications: 'bell',
  sampleDocuments: 'receipt',
  files: 'sheet',
  connections: 'workflow',
  memory: 'history',
  users: 'users',
  documents: 'file',
  'marketing/email': 'chat',
  'payroll/exports': 'download',
  'console/grants': 'lock',
  'console/components': 'package',
  'console/packs': 'upload',
  'console/audit': 'history',
  'console/controls': 'settings',
};

/** The short rail of Shell.module.css, where the drawn tooltips are off: the links then name themselves on hover. */
const SHORT_RAIL = '(min-width: 48rem) and (max-width: 63.9375rem) and (max-height: 60rem)';
const watchShortRail = (changed: () => void) => {
  const query = window.matchMedia?.(SHORT_RAIL);
  query?.addEventListener('change', changed);
  return () => query?.removeEventListener('change', changed);
};

/**
 * The online judge demo's menu (WEB-062): the page list, demo-pages.json, in its groups and order. It is drawn from the list
 * alone, whatever the visitor's roles and the sample company's rights are, so a page that is served is always in it.
 */
function useDemoSections() {
  const nav = useTranslations('shell.nav');
  const group = useTranslations('shell.group');
  const practice = useTranslations('practice');
  const payroll = useTranslations('payroll.nav');
  const team = useTranslations('console.nav');
  const reminders = useTranslations('practiceReminders');
  const ask = useTranslations('practiceAsk');
  const users = useTranslations('settingsUsers');
  const accountant = useTranslations('demoAccountant');
  const tools = useTranslations('demoTools');
  const search = useTranslations('demoSearch');
  const notifications = useTranslations('demoNotifications');
  const documents = useTranslations('demoDocuments');
  const files = useTranslations('demoFiles');
  const connections = useTranslations('demoConnections');
  const memory = useTranslations('demoMemory');
  const controls = useTranslations('demoControls');
  // The entries whose word is not the menu's own (`shell.nav`) or whose address is not the page's own.
  const own: Readonly<Record<string, Partial<NavItem>>> = {
    practice: { label: practice('nav') },
    records: { label: nav('sections.records') },
    departments: { href: `/departments/${fixtureHomes[0]!.id}/` },
    reminders: { label: reminders('title') },
    ask: { label: ask('nav') },
    accountant: { label: accountant('title') },
    tools: { label: tools('title') },
    search: { label: search('title') },
    notifications: { label: notifications('title') },
    documents: { id: 'sampleDocuments', label: documents('title') }, // settings/documents has the id `documents`
    files: { label: files('title') },
    connections: { label: connections('title') },
    memory: { label: memory('title') },
    'settings/users': { label: users('title') },
    onboarding: { label: group('onboarding') },
    'marketing/email': { label: group('email') },
    'payroll/exports': { label: payroll('exports') },
    console: { label: group('console') },
    'console/grants': { label: team('grants') },
    'console/components': { label: team('components') },
    'console/packs': { label: team('packs') },
    'console/audit': { label: team('audit') },
    'console/controls': { label: controls('title') },
  };
  return () => DEMO_GROUPS.map((g) => ({
    id: g,
    heading: group(`heading.${g}`),
    items: DEMO_PAGES.filter((p) => p.group === g && p.ready).map(({ path }): NavItem => {
      const id = path.replace('settings/', '');
      return { id, href: `/${path}/`, ...own[path], label: own[path]?.label ?? nav(id as 'chat') };
    }),
  }));
}

export function SideNav({ claims, buildState, onNavigate }: { claims: SessionClaims; buildState?: string; onNavigate: () => void }) {
  const t = useTranslations('shell.nav');
  const tp = useTranslations('marks.progress');
  const demoSections = useDemoSections();
  const locale = useLocale();
  const pathname = usePathname() ?? '';
  const caller = callerOf(claims);
  const shortRail = useSyncExternalStore(watchShortRail, () => window.matchMedia?.(SHORT_RAIL).matches ?? false, () => false);
  const demo = onlineDemo();
  // The demo's menu is longer than most windows: it scrolls to the page that is open, so it always shows where you are.
  const nav = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!demo) return;
    const box = nav.current?.parentElement;
    const link = nav.current?.querySelector('[aria-current="page"]');
    if (!box || !link) return;
    const [seen, open] = [box.getBoundingClientRect(), link.getBoundingClientRect()];
    // Two rows of room below: "More pages below" (MenuBelow.tsx) may still appear there and takes them.
    if (open.bottom + 2 * open.height > seen.bottom || open.top < seen.top) box.scrollTop += open.top - seen.top - seen.height / 2;
  }, [demo, pathname]);
  const product = buildNav(fixtureData, caller, locale, { home: t('home') }).map((s) => {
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
    // on the real port the server decides who gets the list, so everybody signed in finds the entry (ADR-0159 item 8)
    if (membersLive() || canManageUsers(fixtureBlueprint, caller)) extra.push({ id: 'users', label: t('users'), href: '/settings/users/' });
    if (canEditBranding(fixtureBlueprint, caller)) extra.push({ id: 'branding', label: t('branding'), href: '/settings/branding/' });
    if (canEditDocumentTemplates(fixtureBlueprint, caller)) extra.push({ id: 'documents', label: t('documents'), href: '/settings/documents/' });
    return { ...s, items: [...s.items, ...extra] };
  });
  const sections = demo ? demoSections() : product.map((s) => ({ ...s, heading: t(`sections.${s.id}`) }));
  const hasRecords = demo || sections.some((s) => (s.id as string) === 'records');
  // The plan status: the current build stage, or "Live" once every stage is done.
  const step = stageProgress(buildState);
  const live = step >= BUILD_STAGES.length;
  const stage = BUILD_STAGES[Math.min(step, BUILD_STAGES.length - 1)]!;
  return (
    <nav ref={nav} aria-label={t('label')} className={styles.nav}>
      {sections.map((s) => (
        <section key={s.id} aria-labelledby={`nav-${s.id}`} className={styles.navSection}>
          <h2 id={`nav-${s.id}`} className={styles.navHeading}>
            {s.heading}
          </h2>
          <ul className={styles.navList}>
            {s.items.map((i) => {
              const current = demo ? demoPageOf(pathname) === demoPageOf(i.href) : isCurrent(i, pathname);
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

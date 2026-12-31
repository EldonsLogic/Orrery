'use client';

import { useEffect, useRef, useSyncExternalStore } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { usePathname } from 'next/navigation';
import Link from 'next/link';
import { Icon, Mark, type IconName } from '../../ui';
import { menuFor } from '../../access/pages';
import { fixtureHomes } from '../../departments/fixture';
import type { SessionClaims } from '../../lib/session';
import { onlineDemo } from '../../lib/live';
import { BUILD_STAGES, stageProgress } from '../../lib/buildProgress';
import { DEMO_GROUPS, DEMO_PAGES, demoPageOf } from '../../lib/demoPages';
import type { PlanState } from './SessionProvider';
import styles from './Shell.module.css';

type NavItem = { id: string; label: string; href: string; under?: string };
const isCurrent = (item: NavItem, pathname: string) => pathname.startsWith(item.under ?? item.href);

// Icons through the one Icon component (placeholder set until the brand icon set exists); the label carries the meaning.
export const ICONS: Readonly<Record<string, IconName>> = {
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

/** Without `access` no plan is known, and the menu shows the least. */
export function SideNav({ claims, access, buildState, onNavigate }: { claims: SessionClaims; access?: PlanState; buildState?: string; onNavigate: () => void }) {
  const t = useTranslations('shell.nav');
  const tp = useTranslations('marks.progress');
  const demoSections = useDemoSections();
  const locale = useLocale();
  const pathname = usePathname() ?? '';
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
  const sections = demo
    ? demoSections()
    : menuFor(access?.plan ?? null, claims.roles, locale).map((s) => ({ ...s, heading: t(`sections.${s.id}`), items: s.items.map((i): NavItem => ({ ...i, label: i.label ?? t(i.id as 'chat') })) }));
  // Only the start page is open: say so in the menu, unless the plan is still being read.
  const nothing = !demo && access?.status !== 'loading' && sections.flatMap((s) => s.items).length <= 1;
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
      {!nothing ? null : <p className={styles.navEmpty}>{t('empty')}</p>}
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

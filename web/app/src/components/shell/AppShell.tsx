'use client';

import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { useTranslations } from 'next-intl';
import { mayOpen } from '../../access/pages';
import { Alert, Button, Icon } from '../../ui';
import { inertOutside } from '../../ui/inert';
import { LoadingMark } from '../marks/LoadingMark';
import { SideNav } from './SideNav';
import { MenuBelow } from './MenuBelow';
import { UserMenu } from './UserMenu';
import { LanguageSwitch } from './LanguageSwitch';
import { WorkspaceSwitcher } from './WorkspaceSwitcher';
import { useSession } from './SessionProvider';
import { InlineAskContext } from './inlineAsk';
import { SurfaceContent, UnreadLink, UpdatesProvider } from '../../updates/LiveUpdates';
import type { UpdatesPort } from '../../updates/client';
import { usesDrawer, usesRail } from '../../lib/viewport';
import { dockShown, keyboardOpen } from '../../lib/dock';
import { usePathname } from 'next/navigation';
import Link from 'next/link';
import { demoPageOf } from '../../lib/demoPages';
import styles from './Shell.module.css';

/**
 * Top bar, side navigation (a drawer on narrow screens), skip link and the single main landmark. Pages inside render no <main>.
 * The top bar, navigation and the phone "Ask Seshna" dock are glass chrome (styles/foundation.css); content stays solid.
 */
export function AppShell({ children, brand, updatesPort, demoNotice }: { children: ReactNode; brand?: ReactNode; updatesPort?: UpdatesPort; /** Set only by the online judge demo (ADR-0141): its notice, and a top bar without the sample account. */ demoNotice?: ReactNode }) {
  const demo = demoNotice !== undefined;
  const t = useTranslations('shell');
  const bell = useTranslations('demoNotifications');
  const ask = useTranslations('practiceAsk');
  const pathname = usePathname() ?? '';
  const { session, access, switchFailed, dismissError, retry } = useSession();
  const [drawer, setDrawer] = useState(false);
  // Tablet icon rail: collapsed by default, expanded by its toggle (keyboard focus inside also expands it, in CSS).
  const [rail, setRail] = useState(false);
  const [keyboard, setKeyboard] = useState(false);
  const [inlineAsk, setInlineAsk] = useState(false);
  const toggle = useRef<HTMLButtonElement>(null);
  const railToggle = useRef<HTMLButtonElement>(null);
  const navWrap = useRef<HTMLDivElement>(null);
  const navInner = useRef<HTMLDivElement>(null);
  const onChat = pathname.startsWith('/chat');
  // On the pages of the practice company the dock asks about its figures; elsewhere it opens the interview.
  const askFigures = demo && demoPageOf(pathname)?.group === 'practice';
  const reportInlineAsk = useCallback((inView: boolean) => setInlineAsk(inView), []);

  useEffect(() => {
    if (!drawer && !rail) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      if (drawer) {
        setDrawer(false);
        toggle.current?.focus();
      } else {
        setRail(false);
        railToggle.current?.focus();
      }
    };
    // A press outside the expanded tablet rail closes it too (PR 373 review Low 4); the drawer closes on click, below.
    const onPointer = (e: PointerEvent) => {
      if (drawer || !(e.target instanceof Node)) return;
      if (!document.getElementById('app-nav')?.contains(e.target)) setRail(false);
    };
    document.addEventListener('keydown', onKey);
    document.addEventListener('pointerdown', onPointer);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('pointerdown', onPointer);
    };
  }, [drawer, rail]);

  const ready = session.status === 'ready';
  // The open phone drawer is contained (QA-014 A-09): only it and its menu button are reachable, Tab cycles through them,
  // and a click anywhere else closes it. Click, not pointerdown, so the same tap cannot also activate what was under it.
  useEffect(() => {
    const menu = toggle.current;
    const nav = navWrap.current;
    if (!ready || !drawer || !menu || !nav) return;
    const release = inertOutside(menu, nav);
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Tab') return;
      // The rail toggle shares the navigation but is shown only on tablets.
      const items = [menu, ...Array.from(nav.querySelectorAll<HTMLElement>('a[href], button:not(:disabled)'))].filter(
        (el) => el !== railToggle.current,
      );
      const at = items.indexOf(document.activeElement as HTMLElement);
      e.preventDefault();
      items[at < 0 ? 0 : (at + (e.shiftKey ? -1 : 1) + items.length) % items.length]?.focus();
    };
    const onClick = (e: MouseEvent) => {
      if (!(e.target instanceof Node) || nav.contains(e.target) || menu.contains(e.target)) return;
      setDrawer(false);
      menu.focus();
    };
    document.addEventListener('keydown', onKey);
    document.addEventListener('click', onClick);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('click', onClick);
      release();
    };
  }, [drawer, ready]);

  // Leaving a layout (rotate, resize) closes its drawer or rail so neither can reopen stale.
  useEffect(() => {
    const onResize = () => {
      if (!usesDrawer(window.innerWidth)) setDrawer(false);
      if (!usesRail(window.innerWidth)) setRail(false);
    };
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);

  // The on-screen keyboard (visual viewport shrinks) hides the phone dock so it never sits on the field being typed in.
  useEffect(() => {
    const vv = window.visualViewport;
    if (!vv) return;
    const onVv = () => setKeyboard(keyboardOpen(window.innerHeight, vv.height, vv.scale));
    vv.addEventListener('resize', onVv);
    return () => vv.removeEventListener('resize', onVv);
  }, []);

  const skip = (
    <a href="#main" className={styles.skip}>
      {t('skip')}
    </a>
  );

  if (session.status !== 'ready') {
    return (
      <div className={styles.root}>
        {skip}
        <main id="main" tabIndex={-1} className={styles.stateMain}>
          {/* What the browser pass (QA-014) reads: this screen never counts as the page it stands in for. */}
          <span hidden data-page-state={session.status === 'signedOut' ? 'signed-out' : session.status === 'loading' ? 'loading' : 'error'} />
          {session.status === 'loading' ? <LoadingMark label={t('state.loading')} /> : null}
          {session.status === 'signedOut' ? (
            <Alert tone="info" title={t('state.signedOut.title')}>
              <p>{t('state.signedOut.body')}</p>
              <a className={styles.link} href="/login/">
                {t('state.signedOut.action')}
              </a>
            </Alert>
          ) : null}
          {session.status === 'error' ? (
            <Alert tone="danger" title={t('state.error.title')}>
              <p>{t('state.error.body')}</p>
              <Button onClick={retry}>{t('state.error.retry')}</Button>
            </Alert>
          ) : null}
        </main>
      </div>
    );
  }

  const { claims, memberships, displayName } = session;
  const noWorkspace = !memberships.some((m) => m.status === 'active');
  const menu = (
    <SideNav
      claims={claims}
      access={access}
      buildState={memberships.find((m) => m.tenantId === claims.tenantId)?.buildState}
      onNavigate={() => {
        setDrawer(false);
        setRail(false);
      }}
    />
  );
  return (
    <UpdatesProvider port={updatesPort} enabled={!noWorkspace && !demo && mayOpen(access.plan, claims.roles, '/chat/')}>
      <div className={styles.root}>
        {skip}
        <header className={styles.topBar}>
          <button
            ref={toggle}
            type="button"
            className={styles.menuButton}
            aria-expanded={drawer}
            aria-controls="app-nav"
            onClick={() => setDrawer((v) => !v)}
          >
            <Icon name="menu" size="md" />
            <span className={styles.switcherLabel}>{t('nav.toggle')}</span>
          </button>
          {brand ? (
            <Link href={demo ? '/chat/' : '/home/'} className={styles.brand} aria-label={demo ? t('nav.chat') : t('nav.home')}>
              {brand}
            </Link>
          ) : null}
          {demo ? <span className={styles.demoGap} /> : <WorkspaceSwitcher claims={claims} memberships={memberships} />}
          {demo ? (
            <Link href="/notifications/" className={styles.bell} aria-label={bell('title')}>
              <Icon name="bell" size="md" />
            </Link>
          ) : <UnreadLink />}
          <LanguageSwitch always={demo} />
          {demo ? null : <UserMenu displayName={displayName} claims={claims} />}
        </header>
        <div className={styles.body}>
          <div ref={navWrap} id="app-nav" className={styles.navWrap} data-open={drawer ? 'true' : 'false'} data-rail={demo ? 'full' : rail ? 'expanded' : 'collapsed'}>
            <div className={styles.navInner}>
              <button
                ref={railToggle}
                type="button"
                className={styles.railToggle}
                aria-expanded={rail}
                aria-controls="app-nav"
                onClick={() => setRail((v) => !v)}
              >
                <Icon name={rail ? 'railCollapse' : 'railExpand'} size="md" />
                <span className={styles.switcherLabel}>{t(rail ? 'nav.collapse' : 'nav.expand')}</span>
              </button>
              {/* The demo's menu scrolls in a box of its own, so the button below it covers no page of the menu. */}
              {demo ? (
                <>
                  <div ref={navInner} className={styles.navScroll}>{menu}</div>
                  <MenuBelow box={navInner} />
                </>
              ) : menu}
            </div>
          </div>
          <main id="main" tabIndex={-1} className={styles.main} data-screen={onChat ? 'chat' : undefined} data-notice={demo || undefined} inert={drawer}>
            {demoNotice}
            {switchFailed ? (
              <Alert tone="danger" title={t('workspace.failedTitle')}>
                <p>{t('workspace.failedBody')}</p>
                <Button variant="secondary" onClick={dismissError}>
                  {t('workspace.dismiss')}
                </Button>
              </Alert>
            ) : null}
            {noWorkspace ? (
              <Alert tone="warning" title={t('state.noWorkspace.title')}>
                <span hidden data-page-state="error" />
                {t('state.noWorkspace.body')}
              </Alert>
            ) : (
              <InlineAskContext.Provider value={reportInlineAsk}>
                <SurfaceContent pathname={pathname} className={styles.content}>
                  {children}
                </SurfaceContent>
              </InlineAskContext.Provider>
            )}
          </main>
        </div>
        {onChat || !(demo || mayOpen(access.plan, claims.roles, '/chat/')) ? null : (
          <nav
            aria-label={askFigures ? ask('title') : t('dock.label')}
            className={styles.dock}
            data-hidden={dockShown({ onChat, keyboard, inlineAskInView: inlineAsk }) ? undefined : 'true'}
            inert={drawer || keyboard || inlineAsk}
          >
            <Link href={askFigures ? '/ask/' : '/chat/'} className={styles.dockLink}>
              <span>{askFigures ? ask('title') : t.rich('dock.ask', { brand: (c) => <bdi>{c}</bdi> })}</span>
            </Link>
          </nav>
        )}
      </div>
    </UpdatesProvider>
  );
}

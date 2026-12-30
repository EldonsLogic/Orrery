'use client';

import { useCallback, useEffect, useRef, useState, type KeyboardEvent, type MouseEvent } from 'react';
import Link from 'next/link';
import type { MenuPanel } from '../../site/menu';
import { Icon } from './Icon';
import { LocaleSwitch } from './LocaleSwitch';
import { ThemeToggle } from './ThemeToggle';
import { MegaPanel, type StepLabels } from './MegaPanel';

export interface HeaderLabels {
  nav: string; logo: string; openMenu: string; closeMenu: string; bookDemo: string; signIn: string;
  pricing: string; switchTo: string; themeToLight: string; themeToDark: string;
}
export interface HeaderProps {
  locale: 'ar' | 'en';
  menu: MenuPanel[];
  labels: HeaderLabels;
  steps: StepLabels;
  hrefs: { home: string; pricing: string; demo: string; signIn: string };
}

const DESKTOP = '(min-width: 67.5625rem)';
type OpenedBy = 'hover' | 'click' | 'key';

// Sticky header with the mega menu. Closed panels stay in the HTML (hidden), so links are crawlable. On phones the
// same markup becomes a full-screen drawer with an accordion, so there is no second copy of the links.
export function SiteHeader({ locale, menu, labels, steps, hrefs }: HeaderProps) {
  const [open, setOpen] = useState<string | null>(null);
  const [drawer, setDrawer] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  const triggers = useRef<Record<string, HTMLButtonElement | null>>({});
  const openedBy = useRef<OpenedBy>('click');
  const timer = useRef<number | undefined>(undefined);
  const root = useRef<HTMLElement | null>(null);
  const burger = useRef<HTMLButtonElement | null>(null);

  const close = useCallback((refocus = false) => {
    window.clearTimeout(timer.current);
    setOpen((cur) => {
      if (refocus && cur) triggers.current[cur]?.focus();
      return null;
    });
  }, []);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8);
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      if (open) close(true);
      else if (drawer) {
        // Focus may be on a link inside the drawer that is about to be hidden.
        setDrawer(false);
        burger.current?.focus();
      }
    };
    const onDown = (e: PointerEvent) => {
      if (root.current && !root.current.contains(e.target as Node)) setOpen(null);
    };
    document.addEventListener('keydown', onKey);
    document.addEventListener('pointerdown', onDown);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('pointerdown', onDown);
    };
  }, [open, drawer, close]);

  useEffect(() => {
    document.documentElement.classList.toggle('s-lock', drawer);
    return () => document.documentElement.classList.remove('s-lock');
  }, [drawer]);

  useEffect(() => {
    const mq = window.matchMedia(DESKTOP);
    const onChange = () => { setDrawer(false); setOpen(null); };
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);

  const hoverable = (e: { pointerType: string }) => e.pointerType === 'mouse' && window.matchMedia(DESKTOP).matches;
  const enter = (id: string, e: { pointerType: string }) => {
    if (!hoverable(e)) return;
    window.clearTimeout(timer.current);
    if (open === id) return;
    timer.current = window.setTimeout(() => { openedBy.current = 'hover'; setOpen(id); }, open ? 0 : 120);
  };
  const leave = (id: string, e: { pointerType: string }) => {
    if (!hoverable(e)) return;
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {
      if (openedBy.current === 'hover') setOpen((cur) => (cur === id ? null : cur));
    }, 180);
  };
  const toggle = (id: string) => {
    window.clearTimeout(timer.current);
    if (open === id && openedBy.current !== 'hover') return setOpen(null);
    openedBy.current = 'click';
    setOpen(id);
  };
  const onTriggerKey = (id: string, e: KeyboardEvent<HTMLButtonElement>) => {
    if (e.key !== 'ArrowDown') return;
    e.preventDefault();
    openedBy.current = 'key';
    setOpen(id);
    requestAnimationFrame(() => document.querySelector<HTMLAnchorElement>(`#s-panel-${id} a`)?.focus());
  };
  const onNavClick = (e: MouseEvent) => {
    if ((e.target as HTMLElement).closest('a')) { setOpen(null); setDrawer(false); }
  };

  return (
    <header ref={root} className="s-header" data-scrolled={scrolled} data-drawer={drawer}>
      <div className="s-container s-bar">
        <Link className="s-logo" href={hrefs.home} aria-label={labels.logo}>
          <img className="s-logo-light" src="/brand/lockup-primary.svg" alt="" width="643" height="160" />
          <img className="s-logo-dark" src="/brand/lockup-dark.svg" alt="" width="843" height="360" />
        </Link>
        <div className="s-bar-mobile" onClick={onNavClick}>
          <LocaleSwitch locale={locale} label={labels.switchTo} />
          <Link className="s-btn s-btn-primary" href={hrefs.demo}>{labels.bookDemo}</Link>
        </div>
        <button
          ref={burger}
          type="button"
          className="s-burger"
          aria-expanded={drawer}
          aria-controls="s-drawer"
          aria-label={drawer ? labels.closeMenu : labels.openMenu}
          onClick={() => { setDrawer((d) => !d); setOpen(null); }}
        >
          <Icon name={drawer ? 'close' : 'menu'} />
        </button>
        <div id="s-drawer" className="s-drawer" data-open={drawer} onClick={onNavClick}>
          <nav className="s-nav" aria-label={labels.nav}>
            <ul>
              {menu.map((p) => (
                <li
                  key={p.id}
                  className="s-nav-item"
                  onPointerEnter={(e) => enter(p.id, e)}
                  onPointerLeave={(e) => leave(p.id, e)}
                  onBlur={(e) => { if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget as Node) && openedBy.current !== 'hover') setOpen(null); }}
                >
                  <button
                    type="button"
                    ref={(el) => { triggers.current[p.id] = el; }}
                    className="s-nav-trigger"
                    aria-expanded={open === p.id}
                    aria-controls={`s-panel-${p.id}`}
                    onClick={() => toggle(p.id)}
                    onKeyDown={(e) => onTriggerKey(p.id, e)}
                  >
                    {p.label}
                    <Icon name="chevron" className="s-chevron" />
                  </button>
                  <div data-open={open === p.id} className="s-panel-wrap">
                    <MegaPanel panel={p} steps={steps} />
                  </div>
                </li>
              ))}
              <li className="s-nav-item">
                <Link className="s-nav-link" href={hrefs.pricing}>{labels.pricing}</Link>
              </li>
            </ul>
          </nav>
          <div className="s-actions">
            <ThemeToggle toLight={labels.themeToLight} toDark={labels.themeToDark} />
            <LocaleSwitch locale={locale} label={labels.switchTo} />
            <a className="s-signin" href={hrefs.signIn}>{labels.signIn}</a>
            <Link className="s-btn s-btn-primary" href={hrefs.demo}>{labels.bookDemo}</Link>
          </div>
        </div>
      </div>
    </header>
  );
}

'use client';

import { useEffect } from 'react';
import { usePathname } from 'next/navigation';
import { useTranslations } from 'next-intl';

const ROUTES = ['home', 'chat', 'blueprint', 'onboarding', 'records', 'crm', 'marketing', 'console', 'login', 'reset-password', 'projects', 'manufacturing', 'inbox', 'payroll', 'approval', 'reports', 'departments', 'branding', 'documents', 'practice', 'approvals', 'reminders', 'ask', 'users', 'accountant', 'tools', 'search'] as const;

/** Page title with the product name isolated (U+2068 FSI ... U+2069 PDI), the plain-text form of <bdi>, so the Latin name never reorders an Arabic title. */
export const composeTitle = (page: string | null, name: string): string => {
  const isolated = `\u2068${name}\u2069`;
  return page ? `${page} | ${isolated}` : isolated;
};

/** Sets a per-route document title in the active language (WCAG 2.4.2). Unknown routes keep the default title. */
export function RouteTitle() {
  const t = useTranslations('pwa');
  // These pages are titled by their own words.
  const own: Partial<Record<(typeof ROUTES)[number], string>> = {
    practice: useTranslations('practice')('title'),
    approvals: useTranslations('approvals')('title'),
    reminders: useTranslations('practiceReminders')('title'),
    ask: useTranslations('practiceAsk')('title'),
    users: useTranslations('settingsUsers')('title'),
    accountant: useTranslations('demoAccountant')('title'),
    tools: useTranslations('demoTools')('title'),
    search: useTranslations('demoSearch')('title'),
  };
  const [first, second] = (usePathname() ?? '').split('/').filter(Boolean);
  const route = ROUTES.find((r) => r === (first === 'settings' ? second : first));
  const page = route ? (own[route] ?? t(`pageTitle.${route}`)) : null;
  useEffect(() => {
    const title = composeTitle(page, t('name'));
    const apply = () => {
      if (document.title !== title) document.title = title;
    };
    apply();
    if (!route) return; // such a page may set a title of its own
    // While a page loads, the built document's own title can arrive after this one, so it is set again.
    const watch = new MutationObserver(apply);
    watch.observe(document.head, { subtree: true, childList: true, characterData: true });
    return () => watch.disconnect();
  }, [route, page, t]);
  return null;
}

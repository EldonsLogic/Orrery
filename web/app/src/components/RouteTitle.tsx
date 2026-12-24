'use client';

import { useEffect } from 'react';
import { usePathname } from 'next/navigation';
import { useTranslations } from 'next-intl';

const ROUTES = ['home', 'chat', 'blueprint', 'onboarding', 'records', 'crm', 'marketing', 'console', 'login', 'reset-password', 'projects', 'manufacturing', 'inbox', 'payroll', 'approval', 'reports', 'departments', 'branding', 'documents', 'practice', 'approvals'] as const;

/** Page title with the product name isolated (U+2068 FSI ... U+2069 PDI), the plain-text form of <bdi>, so the Latin name never reorders an Arabic title. */
export const composeTitle = (page: string | null, name: string): string => {
  const isolated = `\u2068${name}\u2069`;
  return page ? `${page} | ${isolated}` : isolated;
};

/** Sets a per-route document title in the active language (WCAG 2.4.2). Unknown routes keep the default title. */
export function RouteTitle() {
  const t = useTranslations('pwa');
  const tpr = useTranslations('practice');
  const ta = useTranslations('approvals');
  const [first, second] = (usePathname() ?? '').split('/').filter(Boolean);
  const route = ROUTES.find((r) => r === (first === 'settings' ? second : first));
  useEffect(() => {
    // The practice company and its approvals are titled by their own words.
    const page = route ? (route === 'practice' ? tpr('title') : route === 'approvals' ? ta('title') : t(`pageTitle.${route}`)) : null;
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
  }, [route, t, ta, tpr]);
  return null;
}

'use client';

import type { ReactNode } from 'react';
import { useLocale } from 'next-intl';
import { Card } from '../../ui';
import { directionOf, isLocale, defaultLocale } from '../../i18n';
import { useOptionalSettings } from '../Providers';
import { LanguageSwitch } from '../shell/LanguageSwitch';
import styles from './Auth.module.css';

/**
 * Centred card on the page background, the language switch below it, or above it (`switchFirst`). `brand` heads the card (platform lockup, or the
 * WEB-008 tenant look on login, with `tenant`). Sets lang and dir on its own root so it stands alone.
 */
export function AuthShell({ title, children, brand, tenant, switchFirst = false }: {
  title: string; children: ReactNode; brand?: ReactNode; tenant?: string;
  /** The language switch heads the page: where the page is long, the first screen offers the other language. */
  switchFirst?: boolean;
}) {
  const raw = useLocale();
  const locale = isLocale(raw) ? raw : defaultLocale;
  const inApp = useOptionalSettings() !== null;
  const languages = inApp ? <LanguageSwitch always /> : null;
  return (
    <main className={styles.page} lang={locale} dir={directionOf(locale)} data-tenant={tenant}>
      {switchFirst ? languages : null}
      <Card as="section" className={styles.panel} aria-labelledby="auth-title">
        {brand}
        <h1 id="auth-title" className={styles.title}>
          {title}
        </h1>
        {children}
      </Card>
      {switchFirst ? null : languages}
    </main>
  );
}

'use client';

import { usePathname } from 'next/navigation';
import { Icon } from './Icon';

// Keeps the same path in the other language. The label is the other language's own name.
export function LocaleSwitch({ locale, label, ariaLabel }: { locale: 'ar' | 'en'; label: string; ariaLabel: string }) {
  const other = locale === 'ar' ? 'en' : 'ar';
  const path = usePathname() || `/${locale}/`;
  const href = path.replace(/^\/(ar|en)(?=\/|$)/, `/${other}`);
  return (
    <a className="s-locale" href={href.endsWith('/') ? href : `${href}/`} hrefLang={other} lang={other} aria-label={ariaLabel}>
      <Icon name="globe" />
      <span>{label}</span>
    </a>
  );
}

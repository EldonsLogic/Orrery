'use client';

import { usePathname } from 'next/navigation';
import { Icon } from './Icon';

// Keeps the same path in the other language. The label is the other language's own name, marked with its language,
// and it is the accessible name too: what is read and said is what is shown (WCAG 2.5.3, 3.1.2).
export function LocaleSwitch({ locale, label }: { locale: 'ar' | 'en'; label: string }) {
  const other = locale === 'ar' ? 'en' : 'ar';
  const path = usePathname() || `/${locale}/`;
  const href = path.replace(/^\/(ar|en)(?=\/|$)/, `/${other}`);
  return (
    <a className="s-locale" href={href.endsWith('/') ? href : `${href}/`} hrefLang={other} lang={other}>
      <Icon name="globe" />
      <span>{label}</span>
    </a>
  );
}

// Footer columns (IA "Footer": six columns), resolved from pages.ts in page-map order.
import type { Locale } from '../i18n';
import type { FooterColumnId } from './pages';
import { PAGES } from './pages';
import { pathFor } from './seo';
import { getT } from './translator';

export const FOOTER_COLUMNS: FooterColumnId[] = ['product', 'modules', 'solutions', 'countries', 'resources', 'company'];

export interface FooterLink { href: string; label: string; external: boolean }
export interface FooterColumn { id: FooterColumnId; heading: string; links: FooterLink[] }

export function buildFooter(locale: Locale): FooterColumn[] {
  const t = getT(locale, 'footer');
  const pages = getT(locale, 'pages');
  return FOOTER_COLUMNS.map((id) => ({
    id,
    heading: t(`columns.${id}`),
    links: PAGES.filter((p) => p.footer === id).map((p) => ({
      href: p.external ?? pathFor(locale, p.path),
      label: pages(`${p.id}.title`),
      external: Boolean(p.external),
    })),
  }));
}

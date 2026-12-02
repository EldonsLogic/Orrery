// Mega menu data (IA "Mega menu" table), resolved to plain strings so the client menu needs no translation hooks.
import type { Locale } from '../i18n';
import type { IconName } from './icons';
import { PAGES, pageById, type MenuColumnId, type MenuPanelId } from './pages';
import { pathFor } from './seo';
import { getT } from './translator';

export interface MenuLink { href: string; title: string; description: string; icon: IconName }
export interface MenuColumn { id: MenuColumnId; heading: string; full: boolean; links: MenuLink[] }
export interface MenuCard { title: string; body: string; cta: string; href: string; icon: IconName }
export interface MenuPanel {
  id: MenuPanelId;
  label: string;
  /** Grid columns for the link area (full-width columns span all of them). */
  cols: number;
  columns: MenuColumn[];
  seeAll: { href: string; label: string };
  card: MenuCard;
}

const PANELS: { id: MenuPanelId; cols: number; seeAll: string; cardTo: string; cardIcon: IconName; full?: MenuColumnId[] }[] = [
  { id: 'product', cols: 4, seeAll: 'modules', cardTo: 'how-it-works', cardIcon: 'assistant', full: ['platform'] },
  { id: 'solutions', cols: 3, seeAll: 'solutions', cardTo: 'solutions/trading-and-distribution', cardIcon: 'trading' },
  { id: 'countries', cols: 2, seeAll: 'countries', cardTo: 'countries', cardIcon: 'country' },
  { id: 'resources', cols: 2, seeAll: 'guides', cardTo: 'guides', cardIcon: 'guides' },
];

export function buildMenu(locale: Locale): MenuPanel[] {
  const nav = getT(locale, 'nav');
  const pages = getT(locale, 'pages');
  return PANELS.map((cfg) => {
    const ids: MenuColumnId[] = [];
    for (const p of PAGES) if (p.menu?.panel === cfg.id && !ids.includes(p.menu.column)) ids.push(p.menu.column);
    const columns = ids.map((id) => ({
      id,
      heading: nav(`columns.${id}`),
      full: cfg.full?.includes(id) ?? false,
      links: PAGES.filter((p) => p.menu?.panel === cfg.id && p.menu.column === id).map((p) => ({
        href: pathFor(locale, p.path),
        title: pages(`${p.id}.title`),
        description: pages(`${p.id}.description`),
        icon: p.icon,
      })),
    }));
    const seeAll = pageById(cfg.seeAll.replaceAll('/', '-'));
    if (!seeAll) throw new Error(`menu: unknown hub ${cfg.seeAll}`);
    return {
      id: cfg.id,
      label: nav(cfg.id),
      cols: cfg.cols,
      columns,
      seeAll: { href: pathFor(locale, seeAll.path), label: nav(`seeAll.${cfg.id}`) },
      card: {
        title: nav(`cards.${cfg.id}.title`),
        body: nav(`cards.${cfg.id}.body`),
        cta: nav(`cards.${cfg.id}.cta`),
        href: pathFor(locale, cfg.cardTo),
        icon: cfg.cardIcon,
      },
    };
  });
}

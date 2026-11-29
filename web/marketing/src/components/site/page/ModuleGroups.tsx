import Link from 'next/link';
import type { Locale } from '../../../i18n';
import { PAGES, type MenuColumnId } from '../../../site/pages';
import { pathFor } from '../../../site/seo';
import { getT } from '../../../site/translator';
import { Icon } from '../Icon';
import { Reveal } from '../Reveal';

const GROUPS: MenuColumnId[] = ['finance', 'operations', 'people', 'customers'];

/** All 19 modules by group: icon, title and one-liner from the page messages. Used by the platform page and the hub. */
export function ModuleGroups({ locale }: { locale: Locale }) {
  const nav = getT(locale, 'nav');
  const pages = getT(locale, 'pages');
  return (
    <div className="s-groups">
      {GROUPS.map((g) => (
        <div key={g} className="s-group">
          <h3 className="s-h3 s-group-title">{nav(`columns.${g}`)}</h3>
          <ul className="s-cards">
            {PAGES.filter((p) => p.group === 'module' && p.menu?.column === g).map((p, i) => (
              <Reveal as="li" key={p.id} delay={i * 50}>
                <Link className="s-link-card" href={pathFor(locale, p.path)}>
                  <span className="s-link-card-icon"><Icon name={p.icon} /></span>
                  <span className="s-link-card-title">{pages(`${p.id}.title`)}</span>
                  <span className="s-link-card-desc">{pages(`${p.id}.description`)}</span>
                </Link>
              </Reveal>
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}

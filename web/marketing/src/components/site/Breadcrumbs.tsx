import Link from 'next/link';
import type { Locale } from '../../i18n';
import type { SitePage } from '../../site/pages';
import { pathFor, trailFor } from '../../site/seo';
import { getT } from '../../site/translator';
import { Icon } from './Icon';

export function Breadcrumbs({ locale, page }: { locale: Locale; page: SitePage }) {
  const common = getT(locale, 'common');
  const pages = getT(locale, 'pages');
  const trail = trailFor(page);
  return (
    <nav className="s-crumbs" aria-label={common('breadcrumb')}>
      <ol>
        <li><Link href={pathFor(locale)}>{common('home')}</Link></li>
        {trail.map((p, i) => (
          <li key={p.id}>
            <Icon name="chevron" className="s-crumb-sep" />
            {i === trail.length - 1 ? <span aria-current="page">{pages(`${p.id}.title`)}</span> : <Link href={pathFor(locale, p.path)}>{pages(`${p.id}.title`)}</Link>}
          </li>
        ))}
      </ol>
    </nav>
  );
}

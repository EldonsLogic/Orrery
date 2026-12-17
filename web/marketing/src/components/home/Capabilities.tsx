import type { Locale } from '../../i18n';
import { CAPABILITY_MODULES, homeCopy, lookup } from '../../site/home';
import { pathFor } from '../../site/seo';
import { getT } from '../../site/translator';

/** Compact grid of business functions, each a link to its module page. Server-rendered, no motion. */
export function Capabilities({ locale }: { locale: Locale }) {
  const copy = homeCopy(locale);
  const pages = getT(locale, 'pages');
  return (
    <section id="platform" className="h-section h-capabilities">
      <div className="s-container">
        <div className="h-heading">
          <h2 className="s-h2">{lookup(copy, 'platform.title')}</h2>
          <p>{lookup(copy, 'platform.description')}</p>
        </div>
        <ul className="h-cap-grid">{CAPABILITY_MODULES.map((slug) => (
          <li key={slug}>
            <a href={pathFor(locale, `modules/${slug}`)}>
              <span className="h-cap-title">{pages(`modules-${slug}.title`)}</span>
              <span className="h-cap-text">{pages(`modules-${slug}.description`)}</span>
            </a>
          </li>
        ))}</ul>
        <a className="h-cap-all" href={pathFor(locale, 'modules')}>{lookup(copy, 'platform.all')}</a>
      </div>
    </section>
  );
}

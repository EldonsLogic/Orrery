import Link from 'next/link';
import type { Locale } from '../../../i18n';
import type { SitePage } from '../../../site/pages';
import { pathFor } from '../../../site/seo';
import { getT } from '../../../site/translator';
import { Breadcrumbs } from '../Breadcrumbs';
import { Icon } from '../Icon';
import { Reveal } from '../Reveal';
import { Rich } from './Rich';

/** Shared hero (secondary is a page path): breadcrumb, eyebrow, H1, answer line, two CTAs, and the visual (demo panel or brand mark) beside it. */
export function PageHero({ locale, page, eyebrow, h1, answer, secondary, children }: {
  locale: Locale; page: SitePage; eyebrow: string; h1: string; answer: string; secondary: string; children: React.ReactNode;
}) {
  const nav = getT(locale, 'nav');
  const pages = getT(locale, 'pages');
  return (
    <section className="s-hero s-hero-split">
      <div className="s-container">
        <Breadcrumbs locale={locale} page={page} />
        <div className="s-hero-grid">
          <Reveal className="s-hero-body">
            <span className="s-eyebrow s-eyebrow-row"><Icon name={page.icon} />{eyebrow}</span>
            <h1 className="s-h1"><Rich text={h1} /></h1>
            <p className="s-lede"><Rich text={answer} /></p>
            <div className="s-cta-row">
              <Link className="s-btn s-btn-primary" href={pathFor(locale, 'contact')}>{nav('bookDemo')}</Link>
              <Link className="s-btn s-btn-secondary" href={pathFor(locale, secondary)}>{pages(`${secondary}.title`)}</Link>
            </div>
          </Reveal>
          <Reveal className="s-hero-visual" delay={120}>{children}</Reveal>
        </div>
      </div>
    </section>
  );
}

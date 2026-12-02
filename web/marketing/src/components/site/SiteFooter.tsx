import Link from 'next/link';
import type { Locale } from '../../i18n';
import { COPYRIGHT_YEAR, CONTACT_EMAIL, SOCIAL_HANDLE } from '../../site/config';
import { buildFooter } from '../../site/footer';
import { pathFor } from '../../site/seo';
import { getT } from '../../site/translator';
import { Icon } from './Icon';
import { LocaleSwitch } from './LocaleSwitch';

// The second complete internal-link map: six columns, then language, contact and copyright.
export function SiteFooter({ locale }: { locale: Locale }) {
  const t = getT(locale, 'footer');
  const common = getT(locale, 'common');
  const columns = buildFooter(locale);
  return (
    <footer className="s-footer" aria-label={t('label')}>
      <div className="s-container">
        <div className="s-footer-grid">
          {columns.map((col) => (
            <nav key={col.id} className="s-footer-col" aria-labelledby={`s-foot-${col.id}`} data-col={col.id}>
              <p className="s-eyebrow" id={`s-foot-${col.id}`}>{col.heading}</p>
              <ul>
                {col.links.map((l) => (
                  <li key={l.href}>
                    {l.external ? (
                      <a href={l.href} rel="noopener">{l.label}<Icon name="external" className="s-flip" /></a>
                    ) : (
                      <Link href={l.href}>{l.label}</Link>
                    )}
                  </li>
                ))}
              </ul>
            </nav>
          ))}
        </div>
        <div className="s-footer-base">
          <Link className="s-logo" href={pathFor(locale)} aria-label={getT(locale, 'nav')('logo')}>
            <img className="s-logo-light" src="/brand/lockup-primary.svg" alt="" width="643" height="160" />
            <img className="s-logo-dark" src="/brand/lockup-dark.svg" alt="" width="843" height="360" />
          </Link>
          <ul className="s-footer-meta">
            <li><LocaleSwitch locale={locale} label={common('switchTo')} ariaLabel={common('switchLabel')} /></li>
            <li><a href={`mailto:${CONTACT_EMAIL}`} dir="ltr" aria-label={`${t('contact')}: ${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a></li>
            <li><span dir="ltr" aria-label={t('social')}>{SOCIAL_HANDLE}</span></li>
          </ul>
          <p className="s-footer-copy">© {COPYRIGHT_YEAR} <bdi>Seshna</bdi>. {t('rights')}</p>
        </div>
      </div>
    </footer>
  );
}

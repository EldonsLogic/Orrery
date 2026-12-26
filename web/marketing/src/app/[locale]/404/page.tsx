import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { isLocale } from '../../../i18n';
import { pathFor } from '../../../site/seo';
import { getT } from '../../../site/translator';

type Props = { params: Promise<{ locale: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  return { title: `${getT(locale, 'notFound')('title')} | Seshna`, robots: { index: false } };
}

// The English one is copied to 404.html (scripts/copy-404.mjs), which the host serves with status 404 by itself.
export default async function Page({ params }: Props) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = getT(locale, 'notFound');
  return (
    <main id="main" className="s-main">
      <span hidden data-page-state="not-found" />
      <section className="s-hero">
        <div className="s-container">
          <div className="s-hero-body">
            <h1 className="s-h1">{t('title')}</h1>
            <p className="s-lede">{t('body')}</p>
            <p><a href={pathFor(locale)}>{t('home')}</a></p>
            {/* The host serves the English page for every unknown address: this is the way to the Arabic one. */}
            {locale === 'en' && <p lang="ar" dir="rtl"><a href="/ar/404/">{getT('ar', 'notFound')('title')}</a></p>}
          </div>
        </div>
      </section>
    </main>
  );
}

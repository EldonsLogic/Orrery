import type { Metadata } from 'next';
import type { ReactNode } from 'react';
import { notFound } from 'next/navigation';
import '@fontsource/cairo/latin-600.css';
import '@fontsource/cairo/latin-700.css';
import '@fontsource/cairo/arabic-600.css';
import '@fontsource/cairo/arabic-700.css';
import '@fontsource/readex-pro/latin-400.css';
import '@fontsource/readex-pro/latin-500.css';
import '@fontsource/readex-pro/arabic-400.css';
import '@fontsource/readex-pro/arabic-500.css';
import { JsonLd } from '../../components/site/JsonLd';
import { SiteFooter } from '../../components/site/SiteFooter';
import { BackToTop } from '../../components/site/BackToTop';
import '../../styles/site-top.css';
import { SiteHeader } from '../../components/site/SiteHeader';
import { Providers } from '../../components/Providers';
import { directionOf, isLocale, locales } from '../../i18n';
import { APP_URL, SITE_PUBLIC } from '../../site/config';
import { buildMenu } from '../../site/menu';
import { organizationLd, pathFor } from '../../site/seo';
import { getT } from '../../site/translator';
import '../../styles/tokens.generated.css';
import '../../styles/tokens.proposed.generated.css';
import '../../styles/site-base.css';
import '../../styles/site-header.css';
import '../../styles/site-pages.css';
import '../../styles/site-module.css';
import '../../styles/site-product.css';
import '../../styles/site-solution.css';
import '../../styles/site-extra.css';
import '../../styles/site-tools.css';
import '../../styles/site-resource.css';
import '../../styles/home-base.css';
import '../../styles/home-hero.css';
import '../../styles/home-sections.css';
import '../../styles/home-modules.css';
import '../../styles/home-screens.css';

export const dynamicParams = false;

// Brand icons, copied from docs/brand/logo to /icons/ at build time by scripts/copy-tokens.mjs.
export const metadata: Metadata = {
  icons: {
    icon: [
      { url: '/icons/favicon.ico', sizes: '48x48' },
      { url: '/icons/favicon.svg', type: 'image/svg+xml' },
    ],
    apple: '/icons/apple-touch-icon.png',
  },
};

export function generateStaticParams() {
  return locales.map((locale) => ({ locale }));
}

export default async function LocaleLayout({ children, params }: { children: ReactNode; params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const nav = getT(locale, 'nav');
  const common = getT(locale, 'common');
  return (
    <html lang={locale} dir={directionOf(locale)} suppressHydrationWarning>
      <head>
        {!SITE_PUBLIC && <meta name="robots" content="noindex,nofollow" />}
        {/* Apply a saved light/dark choice before first paint, so the page never flashes the other theme. */}
        <script dangerouslySetInnerHTML={{ __html: "try{var t=localStorage.getItem('seshna-theme');if(t==='light'||t==='dark')document.documentElement.setAttribute('data-theme',t)}catch(e){}" }} />
      </head>
      <body>
        <a className="s-skip" href="#main">{common('skipToContent')}</a>
        <Providers locale={locale}>
          <SiteHeader
            locale={locale}
            menu={buildMenu(locale)}
            steps={{ draft: nav('steps.draft'), compute: nav('steps.compute'), approve: nav('steps.approve') }}
            labels={{
              nav: nav('label'), logo: nav('logo'), openMenu: nav('openMenu'), closeMenu: nav('closeMenu'),
              bookDemo: nav('bookDemo'), signIn: nav('signIn'), pricing: getT(locale, 'pages')('pricing.title'),
              switchTo: common('switchTo'), switchLabel: common('switchLabel'),
              themeToLight: common('themeToLight'), themeToDark: common('themeToDark'),
            }}
            hrefs={{ home: pathFor(locale), pricing: pathFor(locale, 'pricing'), demo: pathFor(locale, 'contact'), signIn: APP_URL }}
          />
          {children}
          <SiteFooter locale={locale} />
          <BackToTop label={common('backToTop')} />
        </Providers>
        <JsonLd data={organizationLd()} />
      </body>
    </html>
  );
}

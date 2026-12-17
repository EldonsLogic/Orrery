import type { Locale } from '../../i18n';
import { homeCopy } from '../../site/home';
import { Capabilities } from './Capabilities';
import { Closing } from './Closing';
import { Faq } from './Faq';
import { Hero } from './Hero';
import { HomeProvider } from './HomeContext';
import { ScreenShowcase } from './ScreenShowcase';
import { Trust } from './Trust';

/** The home page, one continuous scroll in seven sections: hero, setup, daily operations, capabilities, trust, questions, start. */
export function Home({ locale }: { locale: Locale }) {
  return (
    <HomeProvider copy={homeCopy(locale)} locale={locale}>
      <main id="main" className="h-root">
        <Hero />
        <ScreenShowcase kind="setup" />
        <ScreenShowcase kind="daily" />
        <Capabilities locale={locale} />
        <Trust />
        <Faq />
        <Closing />
      </main>
    </HomeProvider>
  );
}

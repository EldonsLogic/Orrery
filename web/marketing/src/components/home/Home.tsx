import type { Locale } from '../../i18n';
import { homeCopy } from '../../site/home';
import { ChapterBar } from './Chapters';
import { Closing } from './Closing';
import { HeroCarousel } from './HeroCarousel';
import { HomeProvider } from './HomeContext';
import { Platform } from './Platform';
import { Problem } from './Problem';
import { ScreenShowcase } from './ScreenShowcase';
import { Trust } from './Trust';

/** The home page: the partner's sections in his order (hero carousel, problem, setup, daily, platform, trust, closing). */
export function Home({ locale }: { locale: Locale }) {
  return (
    <HomeProvider copy={homeCopy(locale)} locale={locale}>
      <main id="main" className="h-root">
        <HeroCarousel />
        <ChapterBar />
        <Problem />
        <ScreenShowcase kind="setup" />
        <ScreenShowcase kind="daily" />
        <Platform />
        <Trust />
        <Closing />
      </main>
    </HomeProvider>
  );
}

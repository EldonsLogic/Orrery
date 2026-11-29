import { useEffect, useLayoutEffect, useRef } from 'react';
import { Globe2, Layers3, Moon, Pause, Play, ShieldCheck, Sun } from 'lucide-react';
import { t } from './content';
import { HeroField } from './HeroField';
import { ScreenShowcase } from './ScreenShowcase';
import { Gen, HEAD_MS, useGenerate, words } from './Generated';
import { HeroAsk } from './Visuals';
import { dailyScenes, setupScenes } from './screens';
import { Problem, Platform, Trust, Closing } from './Information';
import { usePreferences, type SectionId } from './preferences';

const sections: SectionId[] = ['hero', 'setup', 'daily', 'platform', 'trust'];
let navigating: { id: SectionId; until: number } | null = null;

/** Native anchors retain their URLs; tracking ignores intermediate stops. */
function navigate(id: SectionId) {
  navigating = { id, until: performance.now() + 1500 };
  usePreferences.getState().setActive(id);
  history.replaceState(null, '', id === 'hero' ? location.pathname : `#${id}`);
  document.getElementById(id)?.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth', block: 'start' });
  document.getElementById(id)?.querySelector<HTMLElement>('h1,h2')?.focus({ preventScroll: true });
}

function Header() {
  const { locale, theme, active } = usePreferences();
  return <header className="site-header"><div className="header-inner">
    <a className="brand" href="#hero" aria-label="Seshna" onClick={event => { event.preventDefault(); navigate('hero'); }}><img src={`/brand/seshna-lockup-horizontal-${theme === 'dark' ? 'dark' : 'primary'}.svg`} width="142" height="36" alt="Seshna"/></a>
    <nav className="main-nav" aria-label={t(locale, 'ui.navigation')}>{sections.slice(1).map(id => <a className={active === id ? 'active' : ''} aria-current={active === id ? 'location' : undefined} href={`#${id}`} key={id} onClick={event => { event.preventDefault(); navigate(id); }}>{t(locale, `nav.${id}`)}</a>)}</nav>
    <div className="header-controls"><div className="language-control" aria-label={t(locale, 'ui.language')}><button lang="en" aria-pressed={locale === 'en'} onClick={() => usePreferences.getState().setLocale('en')}>EN</button><span>/</span><button lang="ar" aria-pressed={locale === 'ar'} onClick={() => usePreferences.getState().setLocale('ar')}>ع</button></div><button className="icon-button theme-button" aria-label={t(locale, theme === 'light' ? 'ui.dark' : 'ui.light')} onClick={() => usePreferences.getState().setTheme(theme === 'light' ? 'dark' : 'light')}>{theme === 'light' ? <Sun size={19}/> : <Moon size={18}/>}</button></div>
  </div></header>;
}

function Hero() {
  const locale = usePreferences(s => s.locale);
  const paused = usePreferences(s => s.motionPaused);
  const gen = useGenerate<HTMLDivElement>(2000);
  return <section id="hero" className="hero-section"><HeroField/>
    <div ref={gen.ref} className={`hero-content ${gen.className}`}><p className="hero-eyebrow">{t(locale, 'hero.eyebrow')}</p><h1 tabIndex={-1}><Gen text={t(locale, 'hero.line1')} base={150}/><span className="hero-line2"><Gen text={t(locale, 'hero.line2')} base={150 + words(t(locale, 'hero.line1')) * HEAD_MS}/></span></h1><p className="hero-description"><Gen text={t(locale, 'hero.description')} base={700}/></p><div className="hero-actions"><a className="primary-button" href="#setup" onClick={event => { event.preventDefault(); navigate('setup'); }}>{t(locale, 'ui.explore')}</a><a className="secondary-button" href="#daily" onClick={event => { event.preventDefault(); navigate('daily'); }}>{t(locale, 'nav.daily')}</a></div><HeroAsk/><span className="hero-note">{t(locale, 'hero.note')}</span></div>
    <div className="hero-base"><div className="hero-benefits">{[Globe2, ShieldCheck, Layers3].map((Icon, index) => <span key={index}><Icon size={16}/>{t(locale, `hero.benefit${index + 1}`)}</span>)}</div><button className="motion-toggle" aria-pressed={paused} onClick={() => usePreferences.getState().toggleMotion()}>{paused ? <Play size={13}/> : <Pause size={13}/>}<span>{t(locale, paused ? 'ui.resumeMotion' : 'ui.pauseMotion')}</span></button></div>
  </section>;
}

/** Page enhancements never control or lock normal document scrolling. */
function usePageBehavior() {
  useEffect(() => {
    let scheduled = false;
    const read = () => {
      scheduled = false;
      let active: SectionId = 'hero';
      sections.forEach(id => { if ((document.getElementById(id)?.getBoundingClientRect().top ?? Infinity) <= innerHeight * .3) active = id; });
      if (navigating && performance.now() < navigating.until && (active !== navigating.id || navigating.until === Infinity)) return;
      navigating = null;
      if (active !== usePreferences.getState().active) usePreferences.getState().setActive(active);
    };
    const scroll = () => { if (!scheduled) { scheduled = true; requestAnimationFrame(read); } };
    const interrupt = () => { navigating = null; };
    addEventListener('scroll', scroll, { passive: true }); addEventListener('resize', scroll);
    addEventListener('wheel', interrupt, { passive: true }); addEventListener('touchstart', interrupt, { passive: true });
    const observer = new IntersectionObserver(entries => entries.forEach(entry => { if (entry.isIntersecting) { entry.target.classList.add('revealed'); observer.unobserve(entry.target); } }), { threshold: .08 });
    document.querySelectorAll('.reveal-section').forEach(el => observer.observe(el));
    return () => { observer.disconnect(); removeEventListener('scroll', scroll); removeEventListener('resize', scroll); removeEventListener('wheel', interrupt); removeEventListener('touchstart', interrupt); };
  }, []);
}

/** Informative content surrounds two independent official A2UI composition showcases. */
export function App() {
  const locale = usePreferences(s => s.locale);
  const theme = usePreferences(s => s.theme);
  const initial = useRef(true);
  usePageBehavior();
  useLayoutEffect(() => {
    const hash = location.hash.slice(1) as SectionId;
    const id = initial.current && sections.includes(hash) ? hash : usePreferences.getState().active;
    initial.current = false;
    document.documentElement.lang = locale; document.documentElement.dir = locale === 'ar' ? 'rtl' : 'ltr';
    document.title = `Seshna — ${t(locale, 'hero.line1')} ${t(locale, 'hero.line2')}`;
    document.querySelector('meta[name="description"]')?.setAttribute('content', t(locale, 'hero.description'));
    const destination = { id, until: Infinity };
    navigating = destination;
    usePreferences.getState().setActive(id);
    document.getElementById(id)?.scrollIntoView({ behavior: 'instant', block: 'start' });
    // Arabic font subsets can arrive after the first layout. Realign once they
    // settle, unless a pointer/keyboard navigation has already replaced ours.
    let frame = 0, cancelled = false;
    void document.fonts.ready.then(() => {
      if (cancelled || navigating !== destination) return;
      frame = requestAnimationFrame(() => {
        if (cancelled || navigating !== destination) return;
        document.getElementById(id)?.scrollIntoView({ behavior: 'instant', block: 'start' });
        destination.until = performance.now() + 300;
      });
    });
    return () => { cancelled = true; cancelAnimationFrame(frame); };
  }, [locale]);
  useLayoutEffect(() => { document.documentElement.dataset.theme = theme; }, [theme]);
  return <><a className="skip-link" href="#main">{t(locale, 'ui.skip')}</a><Header/><main id="main"><Hero/><Problem/><ScreenShowcase kind="setup" scenes={setupScenes}/><ScreenShowcase kind="daily" scenes={dailyScenes}/><Platform/><Trust/><Closing/></main><footer className="site-footer"><div className="section-container"><a href="#hero" aria-label="Seshna" onClick={event => { event.preventDefault(); navigate('hero'); }}><img src={`/brand/seshna-lockup-horizontal-${theme === 'dark' ? 'dark' : 'primary'}.svg`} alt="Seshna" width="120" height="30"/></a><p>{t(locale, 'ui.footer')}</p><span>{t(locale, 'ui.local')}</span></div></footer></>;
}

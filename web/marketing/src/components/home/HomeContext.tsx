'use client';

import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react';
import type { Locale } from '../../i18n';
import { lookup, type HomeCopy } from '../../site/home';

// The home page's copy and its one shared piece of state: the "Pause motion" switch that every loop and canvas obeys.
type Ctx = { copy: HomeCopy; locale: Locale; rtl: boolean; paused: boolean; toggleMotion: () => void; pause: () => void };
const HomeCtx = createContext<Ctx | null>(null);

export function HomeProvider({ copy, locale, children }: { copy: HomeCopy; locale: Locale; children: ReactNode }) {
  const [paused, setPaused] = useState(false);
  const toggleMotion = useCallback(() => setPaused((p) => !p), []);
  const pause = useCallback(() => setPaused(true), []);
  const value = useMemo(() => ({ copy, locale, rtl: locale === 'ar', paused, toggleMotion, pause }), [copy, locale, paused, toggleMotion, pause]);
  return <HomeCtx.Provider value={value}>{children}</HomeCtx.Provider>;
}

export function useHome(): Ctx {
  const ctx = useContext(HomeCtx);
  if (!ctx) throw new Error('useHome outside HomeProvider');
  return ctx;
}

/** Text lookup: `t('hero.line1')`. */
export function useT(): (key: string) => string {
  const { copy } = useHome();
  return useCallback((key: string) => lookup(copy, key), [copy]);
}

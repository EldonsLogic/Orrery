import { create } from 'zustand';
import { z } from 'zod';

export type Locale = 'en' | 'ar';
export type Theme = 'light' | 'dark';
export type SectionId = 'hero' | 'setup' | 'daily' | 'platform' | 'trust';

const darkQuery = '(prefers-color-scheme: dark)';
const systemTheme = (): Theme => (typeof matchMedia === 'function' && matchMedia(darkQuery).matches ? 'dark' : 'light');

/** Presentation preferences only. The theme follows the system until the visitor picks one. */
export const usePreferences = create<{
  locale: Locale; theme: Theme; themeChosen: boolean; motionPaused: boolean; active: SectionId;
  setLocale: (value: unknown) => void; setTheme: (value: unknown) => void;
  setActive: (value: SectionId) => void; toggleMotion: () => void;
}>((set) => ({
  locale: 'en', theme: systemTheme(), themeChosen: false, motionPaused: false, active: 'hero',
  setLocale(value) { const parsed = z.enum(['en', 'ar']).safeParse(value); if (parsed.success) set({ locale: parsed.data }); },
  setTheme(value) { const parsed = z.enum(['light', 'dark']).safeParse(value); if (parsed.success) set({ theme: parsed.data, themeChosen: true }); },
  setActive(value) { set({ active: value }); },
  toggleMotion() { set(state => ({ motionPaused: !state.motionPaused })); },
}));

// Follow live system changes (for example a scheduled dark mode) unless the visitor chose a theme.
if (typeof matchMedia === 'function') {
  matchMedia(darkQuery).addEventListener('change', () => { if (!usePreferences.getState().themeChosen) usePreferences.setState({ theme: systemTheme() }); });
}

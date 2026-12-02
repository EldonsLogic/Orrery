'use client';

import { useEffect, useState } from 'react';
import { Moon, Sun } from 'lucide-react';

export const THEME_KEY = 'seshna-theme';
type Theme = 'light' | 'dark';

const effective = (): Theme => {
  const set = document.documentElement.getAttribute('data-theme');
  if (set === 'light' || set === 'dark') return set;
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
};

/** Light/dark switch. The site follows the system until the visitor picks one; the choice is remembered. */
export function ThemeToggle({ toLight, toDark }: { toLight: string; toDark: string }) {
  const [theme, setTheme] = useState<Theme | null>(null);
  useEffect(() => {
    setTheme(effective());
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    const onSystem = () => setTheme(effective());
    mq.addEventListener('change', onSystem);
    return () => mq.removeEventListener('change', onSystem);
  }, []);
  const flip = () => {
    const next: Theme = effective() === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    try { localStorage.setItem(THEME_KEY, next); } catch { /* storage blocked: the choice lasts this page only */ }
    setTheme(next);
  };
  const label = theme === 'dark' ? toLight : toDark;
  return (
    <button type="button" className="s-theme" onClick={flip} aria-label={label} title={label}>
      {theme === 'dark' ? <Sun size={18} aria-hidden="true" /> : <Moon size={18} aria-hidden="true" />}
    </button>
  );
}

// @vitest-environment jsdom
// QA-014 browser pass: the language link is named by what it shows, and closing the phone menu keeps the focus.
import { createElement } from 'react';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { SiteHeader } from '../components/site/SiteHeader';

vi.mock('next/navigation', () => ({ usePathname: () => '/en/' }));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const roots: Root[] = [];
// Unmounted, or React goes on working after the test window is gone.
afterEach(() => { act(() => { for (const root of roots.splice(0)) root.unmount(); }); document.body.innerHTML = ''; });

function mount() {
  window.matchMedia = ((query: string) => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {} })) as unknown as typeof window.matchMedia;
  const host = document.createElement('div');
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  const labels = { nav: 'Main', logo: 'Home', openMenu: 'Open menu', closeMenu: 'Close menu', bookDemo: 'Book', signIn: 'Sign in', pricing: 'Pricing', switchTo: 'العربية', themeToLight: 'Light', themeToDark: 'Dark' };
  act(() => { root.render(createElement(SiteHeader, { locale: 'en', menu: [], labels, steps: { draft: 'd', compute: 'c', approve: 'a' }, hrefs: { home: '/en/', pricing: '/en/pricing/', demo: '/en/contact/', signIn: '/login/' } })); });
  return host;
}

describe('site header (QA-014)', () => {
  it('names the language link by the text it shows, in that language', () => {
    for (const link of mount().querySelectorAll('a.s-locale')) {
      expect(link.getAttribute('aria-label')).toBeNull();
      expect(link.getAttribute('lang')).toBe('ar');
      expect(link.textContent).toBe('العربية');
    }
  });
  it('returns focus to the menu button when Escape closes the menu from inside it', () => {
    const host = mount();
    const burger = host.querySelector<HTMLButtonElement>('button.s-burger')!;
    act(() => { burger.click(); });
    host.querySelector<HTMLAnchorElement>('#s-drawer a')!.focus();
    act(() => { document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' })); });
    expect(burger.getAttribute('aria-expanded')).toBe('false');
    expect(document.activeElement).toBe(burger);
  });
});

// @vitest-environment jsdom
// QA-014 A-09: the phone drawer keeps Tab inside itself and its menu button, and closes on a click outside it.
import { afterEach, describe, expect, it } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { Providers } from '../Providers';
import { AppShell } from './AppShell';
import { SessionProvider, useSession } from './SessionProvider';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let host: HTMLElement | null = null;
afterEach(() => { act(() => root?.unmount()); host?.remove(); root = null; host = null; });

let signOut: () => Promise<void>;
function Probe() {
  signOut = useSession().signOut;
  return null;
}

function mount() {
  // jsdom has no matchMedia; the shell's theme hook needs it.
  window.matchMedia ??= ((query: string) => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {} })) as unknown as typeof window.matchMedia;
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  act(() => root!.render(
    <Providers>
      <SessionProvider>
        <Probe />
        <AppShell><button type="button">page</button></AppShell>
      </SessionProvider>
    </Providers>,
  ));
  const nav = host.querySelector<HTMLElement>('#app-nav')!;
  const toggle = host.querySelector<HTMLButtonElement>('header button[aria-controls="app-nav"]')!;
  const railToggle = nav.querySelector<HTMLButtonElement>('button[aria-controls="app-nav"]')!;
  const links = Array.from(nav.querySelectorAll<HTMLAnchorElement>('a[href]'));
  return { nav, toggle, railToggle, links, main: host.querySelector('main')!, header: host.querySelector('header')! };
}
const click = (el: Element) => act(() => { (el as HTMLElement).click(); });
const press = (el: Element) => act(() => { el.dispatchEvent(new Event('pointerdown', { bubbles: true })); });
const key = (k: string, shiftKey = false) => {
  const e = new KeyboardEvent('keydown', { key: k, shiftKey, bubbles: true, cancelable: true });
  act(() => { (document.activeElement ?? document.body).dispatchEvent(e); });
  return e;
};

describe('phone drawer (QA-014 A-09)', () => {
  it('closes on a click outside it and returns focus to the menu button', () => {
    const ui = mount();
    click(ui.toggle);
    ui.links[0]!.focus();
    click(ui.main);
    expect(ui.nav.dataset.open).toBe('false');
    expect(document.activeElement).toBe(ui.toggle);
  });
  it('stays open on a click inside it, and the menu button still toggles once', () => {
    const ui = mount();
    click(ui.toggle);
    expect(ui.nav.dataset.open).toBe('true');
    click(ui.nav);
    expect(ui.nav.dataset.open).toBe('true');
    press(ui.toggle);
    click(ui.toggle);
    expect(ui.nav.dataset.open).toBe('false');
  });
  it('wraps Tab between the menu button and the last link, both ways', () => {
    const ui = mount();
    click(ui.toggle);
    const last = ui.links[ui.links.length - 1]!;
    last.focus();
    expect(key('Tab').defaultPrevented).toBe(true);
    expect(document.activeElement).toBe(ui.toggle);
    expect(key('Tab', true).defaultPrevented).toBe(true);
    expect(document.activeElement).toBe(last);
  });
  it('goes from the menu button into the drawer, skipping the tablet-only rail toggle', () => {
    const ui = mount();
    click(ui.toggle);
    ui.toggle.focus();
    expect(key('Tab').defaultPrevented).toBe(true);
    expect(document.activeElement).toBe(ui.links[0]);
    expect(key('Tab', true).defaultPrevented).toBe(true);
    expect(document.activeElement).toBe(ui.toggle);
  });
  it('pulls focus back in when it has left the drawer', () => {
    const ui = mount();
    click(ui.toggle);
    (document.activeElement as HTMLElement | null)?.blur();
    key('Tab');
    expect(document.activeElement).toBe(ui.toggle);
  });
  it('makes the rest of the page inert while open and restores it on close', () => {
    const ui = mount();
    const outside = [host!.querySelector<HTMLElement>('a[href="#main"]')!, ...Array.from(ui.header.children).filter((c) => c !== ui.toggle)] as HTMLElement[];
    expect(outside.length).toBeGreaterThan(2);
    click(ui.toggle);
    for (const el of outside) expect(el.inert).toBe(true);
    expect(ui.toggle.inert).toBeFalsy();
    expect(ui.nav.inert).toBeFalsy();
    key('Escape');
    expect(ui.nav.dataset.open).toBe('false');
    for (const el of outside) expect(el.inert).toBeFalsy();
  });
  it('lets go of the page if the session ends while it is open', async () => {
    const ui = mount();
    click(ui.toggle);
    await act(() => signOut());
    expect(host!.querySelector<HTMLElement>('a[href="#main"]')!.inert).toBeFalsy();
    expect(key('Tab').defaultPrevented).toBe(false);
  });
  it('leaves Tab alone while closed, and the tablet rail still closes on an outside press', () => {
    const ui = mount();
    expect(key('Tab').defaultPrevented).toBe(false);
    click(ui.railToggle);
    expect(ui.nav.dataset.rail).toBe('expanded');
    press(ui.main);
    expect(ui.nav.dataset.rail).toBe('collapsed');
  });
});

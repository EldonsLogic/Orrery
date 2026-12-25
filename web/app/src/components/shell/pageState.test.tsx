// @vitest-environment jsdom
// QA-014: every screen that stands in for a page says so, so that the browser pass never counts it as that page; and the
// short tablet rail, which has no drawn tooltips, names its links on hover.
import { act, createElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { renderToString } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import AppError from '../../app/(app)/error';
import RootError from '../../app/error';
import GlobalError from '../../app/global-error';
import { PracticeState } from '../../home/PracticeState';
import { PracticeStates } from '../practice/PracticeStates';
import { Providers } from '../Providers';
import { AppShell } from './AppShell';
import { SessionProvider } from './SessionProvider';

vi.mock('next/navigation', () => ({ usePathname: () => '/home/', useRouter: () => ({ push() {}, replace() {}, refresh() {} }) }));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const roots: Root[] = [];
afterEach(() => { act(() => { for (const root of roots.splice(0)) root.unmount(); }); document.body.innerHTML = ''; vi.unstubAllGlobals(); });

const stateOf = (child: React.ReactNode) => /data-page-state="([^"]+)"/.exec(renderToString(<Providers>{child}</Providers>))?.[1];
const reset = () => {};

describe('screens that stand in for a page (QA-014)', () => {
  it('each of the three error files marks itself', () => {
    expect(stateOf(<AppError error={new Error('x')} reset={reset} />)).toBe('error');
    expect(stateOf(<RootError error={new Error('x')} reset={reset} />)).toBe('error');
    expect(renderToString(<GlobalError error={new Error('x')} reset={reset} />)).toContain('data-page-state="error"');
  });
  it('the practice pages say that they are loading, signed out or did not load', () => {
    expect(stateOf(<PracticeStates answer={null} retry={reset} />)).toBe('loading');
    expect(stateOf(<PracticeStates answer={{ kind: 'signedOut' }} retry={reset} />)).toBe('signed-out');
    expect(stateOf(<PracticeStates answer={{ kind: 'error' } as never} retry={reset} />)).toBe('error');
    expect(stateOf(<PracticeState state={{ kind: 'loading' }} retry={reset} />)).toBe('loading');
    expect(stateOf(<PracticeState state={{ kind: 'error' } as never} retry={reset} />)).toBe('error');
  });
});

function mount(shortRail: boolean) {
  vi.stubGlobal('matchMedia', (query: string) => ({ matches: shortRail && query.includes('max-height: 60rem'), media: query, addEventListener() {}, removeEventListener() {} }));
  const host = document.body.appendChild(document.createElement('div'));
  const root = createRoot(host);
  roots.push(root);
  act(() => { root.render(createElement(Providers, null, createElement(SessionProvider, null, createElement(AppShell, null, 'x')))); });
  return [...host.querySelectorAll('a[data-label]')];
}

describe('short tablet rail', () => {
  it('names each link on hover there, and only there', () => {
    const links = mount(true);
    expect(links.length).toBeGreaterThan(0);
    for (const link of links) expect(link.getAttribute('title')).toBe(link.getAttribute('data-label'));
    for (const link of mount(false)) expect(link.getAttribute('title')).toBeNull();
  });
});

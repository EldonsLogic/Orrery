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
import { messages } from '../../i18n';
import { PracticeState } from '../../home/PracticeState';
import { PracticeStates } from '../practice/PracticeStates';
import { Providers } from '../Providers';
import { DocumentTemplatesEditor } from '../settings/documents/DocumentTemplatesScreen';
import { FactoryScreen } from '../factory/FactoryScreen';
import { ConsoleProvider } from '../console/ConsoleProvider';
import { TryPlanPage } from '../../approval/TryPlanPage';
import { FIXTURE_NOW } from '../../console/fixture';
import { DemoGate } from '../../demo/DemoArea';
import { fixturePort } from '../../factory/port';
import { DEFAULT_TEMPLATES, LoadRefused, createFakeDocumentTemplatesPort, type DocumentTemplatesPort } from '../../settings/documents/port';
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

/** Draws `child` in a browser document and waits for the answers it asks for. */
async function drawn(child: React.ReactNode) {
  const host = document.body.appendChild(document.createElement('div'));
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(<Providers initialLocale="en">{child}</Providers>); });
  await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
  return host;
}
const marksOf = (host: Element) => [...host.querySelectorAll<HTMLElement>('[data-page-state]')].map((el) => el.dataset.pageState);

describe('screens that stand in for a page once an answer came (QA-014)', () => {
  it('the demo says that it could not ask for the session', async () => {
    vi.stubGlobal('fetch', async () => new Response('not found', { status: 404 }));
    expect(marksOf(await drawn(<DemoGate>the page</DemoGate>))).toEqual(['error']);
    vi.stubGlobal('fetch', async () => Response.json({ signedIn: true }));
    const host = await drawn(<DemoGate>the page</DemoGate>);
    expect([marksOf(host), host.textContent]).toEqual([[], 'the page']);
  });
  it('"Try your plan" says that it is loading, then that it did not load', async () => {
    const services = { url: '', token: '', online: true };
    expect(stateOf(<TryPlanPage services={services} />)).toBe('loading');
    vi.stubGlobal('fetch', async () => new Response('not found', { status: 404 }));
    expect(marksOf(await drawn(<TryPlanPage services={services} />))).toEqual(['error']);
  });
  it('the component requests say that they did not load', async () => {
    const claims = { realm: 'staff' as const, staffId: 'staff-fixture-1', roles: ['owner'], mfaSatisfied: true, sessionVersion: 1 };
    const port = { ...fixturePort, list: async () => ({ ok: false as const, code: 'unavailable' }) } as typeof fixturePort;
    const host = await drawn(<ConsoleProvider claims={claims} currentSessionVersion={1} assumeAudited now={FIXTURE_NOW}><FactoryScreen port={port} /></ConsoleProvider>);
    expect(marksOf(host)).toEqual(['error']);
  });
  it.each([['session', 'signed-out'], ['failed', 'error']] as const)('the document templates, answer "%s": %s', async (code, mark) => {
    const port: DocumentTemplatesPort = { ...createFakeDocumentTemplatesPort(), load: async () => { throw code === 'session' ? new LoadRefused('session') : new Error('x'); } };
    expect(marksOf(await drawn(<DocumentTemplatesEditor port={port} initial={null} />))).toEqual([mark]);
  });
});

describe('document templates: a button that goes away gives its focus on (2.4.3)', () => {
  const press = async (host: Element, name: string) => {
    const button = [...host.querySelectorAll('button')].find((b) => b.textContent?.includes(name))!;
    button.focus();
    await act(async () => { button.click(); });
    expect(button.isConnected).toBe(false);
  };
  const t = messages.en.documents;
  it('"use the logo of the branding" to the logo switch', async () => {
    const saved = { version: 1, mayChange: true, settings: { ...DEFAULT_TEMPLATES, logoAssetId: 'asset-1' } };
    const host = await drawn(<DocumentTemplatesEditor port={createFakeDocumentTemplatesPort()} initial={saved} />);
    await press(host, t.logo.useBranding);
    expect((document.activeElement as HTMLInputElement).labels?.[0]?.textContent).toBe(t.logo.show);
  });
  it('"load the newest" to the title', async () => {
    const port: DocumentTemplatesPort = { ...createFakeDocumentTemplatesPort(), save: async () => ({ ok: false, code: 'conflict' }) };
    const host = await drawn(<DocumentTemplatesEditor port={port} initial={null} />);
    await act(async () => { [...host.querySelectorAll('button')].find((b) => b.textContent === t.save)!.click(); });
    await press(host, t.loadNewest);
    expect(document.activeElement).toBe(host.querySelector('h1'));
  });
});

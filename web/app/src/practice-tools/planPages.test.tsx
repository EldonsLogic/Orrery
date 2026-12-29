// @vitest-environment jsdom
// WEB-062, slice E2: what the assistant may do, search as one role, and the accountant's view. The service is a fake; no request leaves the
// test. The fixture is real output of services/studio/practice (test_the_fixture_of_the_web_tests_is_real_output keeps it so).
import { readFileSync } from 'node:fs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, type ReactElement, type ReactNode } from 'react';
import { renderToString } from 'react-dom/server';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import axe from 'axe-core';
import { messages, type Locale } from '../i18n';
import ToolsPage from '../app/(app)/tools/page';
import SearchPage from '../app/(app)/search/page';
import AccountantPage from '../app/(app)/accountant/page';
import { RouteTitle } from '../components/RouteTitle';
import { Providers } from '../components/Providers';
import RootLayout from '../app/layout';
import { SlowNote } from './SlowNote';
import { WAIT_MS } from '../demo/api';
import { BUSY_GAPS } from '../demo/patient';
import fixture from './answers.fixture.json';

const notFound = vi.hoisted(() =>
  vi.fn(() => {
    throw new Error('NEXT_NOT_FOUND');
  }),
);
const path = vi.hoisted(() => ({ now: '/' }));
vi.mock('next/navigation', () => ({ notFound, usePathname: () => path.now }));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let host: HTMLElement;
const replace = vi.fn();
type Reply = { status: number; body: unknown };
const serve = (answer: (path: string, sent: { role?: string; text?: string }) => Reply) => {
  const f = vi.fn(async (path: string, init?: RequestInit) => {
    const { status, body } = answer(path, init?.body ? JSON.parse(String(init.body)) : {});
    return new Response(JSON.stringify(body), { status });
  });
  vi.stubGlobal('fetch', f);
  return f;
};
const ok = (body: unknown) => () => ({ status: 200, body });
const settle = () => act(async () => new Promise((r) => setTimeout(r, 0)));
async function mount(page: ReactNode, locale: Locale = 'en') {
  host = document.body.appendChild(document.createElement('main'));
  root = createRoot(host);
  await act(async () => root!.render(<NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">{page}</NextIntlClientProvider>));
  await settle();
}
const choose = async (value: string) => {
  const select = host.querySelector('select')!;
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')!.set!.call(select, value);
    select.dispatchEvent(new Event('change', { bubbles: true }));
  });
  await settle();
};
const type = async (value: string) => {
  const input = host.querySelector('input')!;
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, value);
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await act(async () => host.querySelector('form')!.requestSubmit());
  await settle();
};
const axeClean = async () =>
  (await axe.run(document.body, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] }, rules: { 'color-contrast': { enabled: false } } })).violations.map((v) => v.id);
const PAGES = { tools: { page: ToolsPage, body: fixture.tools }, search: { page: SearchPage, body: fixture.search.owner }, accountant: { page: AccountantPage, body: fixture.accountant } };
const everyPage = Object.entries(PAGES).map(([name, { page: Page, body }]) => ({ name, Page, body }));

beforeEach(() => {
  vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1');
  vi.stubGlobal('location', { ...window.location, replace });
});
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.innerHTML = '';
  replace.mockReset();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe.each(everyPage)('the $name page', ({ name, Page, body }) => {
  it('is there in the online demo only', () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    expect(() => (Page as () => ReactNode)()).toThrow('NEXT_NOT_FOUND');
  });
  it.each(['en', 'ar'] as const)('has one main heading and no accessibility fault in %s', async (locale) => {
    serve(ok(body));
    await mount(<Page />, locale);
    const block = { tools: 'demoTools', search: 'demoSearch', accountant: 'demoAccountant' }[name] as 'demoTools';
    expect([...host.querySelectorAll('h1')].map((h) => h.textContent)).toEqual([messages[locale][block].title]);
    expect(host.querySelectorAll('li').length).toBeGreaterThan(0);
    for (const d of host.querySelectorAll('details')) d.open = true;
    expect(await axeClean()).toEqual([]);
  });
  it.each([
    ['is not marked as a stand-in', { ...body, standIn: false }],
    ['misses its list', { ...body, types: undefined, hits: undefined, sections: undefined }],
    ['is empty', null],
  ])('draws nothing of an answer that %s', async (_, broken) => {
    serve(ok(broken));
    await mount(<Page />);
    expect(host.querySelectorAll('li, dl, details')).toHaveLength(0);
    expect(host.textContent).toContain(messages.en.practice.error.title);
  });
  it('sends a visitor without an approved plan to the approval, and a signed-out one to the sign-in', async () => {
    serve(() => ({ status: 409, body: { error: { code: 'not_approved' } } }));
    await mount(<Page />);
    expect(host.querySelector('a[href^="/approval"]')).not.toBeNull();
    act(() => root!.unmount());
    serve(() => ({ status: 401, body: {} }));
    await mount(<Page />);
    expect(replace).toHaveBeenCalledWith('/demo/');
  });
});

describe('what the assistant may do', () => {
  it('starts with the figures of the plan and with what only a person may do', async () => {
    const f = serve(ok(fixture.tools));
    await mount(<ToolsPage />);
    expect(f).toHaveBeenCalledWith('/v1/demo/tools', expect.objectContaining({ credentials: 'same-origin', redirect: 'error' }));
    expect([...host.querySelectorAll('dl')[0]!.querySelectorAll('dd')].map((d) => d.textContent)).toEqual(['91', '76', '15']);
    expect(host.textContent).toContain('the plan you approved for Al Noor Trading');
    expect(host.querySelectorAll('details')).toHaveLength(15);
    expect(host.textContent).toContain('This is a list of what your plan allows through the chat. A role that your plan keeps out of the chat, such as the auditor, is not named here. Nothing runs from this page, and no real system has been built from your plan. Parts of the code that checks these rights exist; they are not connected to a real system.');
    expect(host.textContent).toContain('The assistant may do or prepare76');
    const asks = fixture.tools.types.flatMap((type) => type.actions).filter((a) => a.assistant === 'asks').length;
    expect(asks).toBeGreaterThan(0);
    expect(host.textContent).toContain(`Of the 76 the assistant may do or prepare, 31 only read information and ${asks} need a person's yes every time.`);
    expect(host.textContent).toContain(messages.en.demoTools.notAsked);
    expect(host.textContent).toContain('Who may use it');
    expect([...host.querySelectorAll('details')].every((d) => d.textContent!.includes(messages.en.demoTools.says.never))).toBe(true);
    await choose('3');
    expect(host.querySelectorAll('details')).toHaveLength(fixture.tools.levels[3]!);
    expect(host.querySelector('option[value="3"]')!.textContent).toBe(`Risk 3 of 4 (${fixture.tools.levels[3]})`);
    const first = host.querySelector('details')!;
    expect(first.querySelector('summary')!.textContent).toContain('Risk 3 of 4');
    expect(first.querySelector('summary + div')!.textContent).toContain(messages.en.demoTools.level['3']);
    expect([...host.querySelectorAll('details')].every((d) => d.textContent!.includes(messages.en.demoTools.says.never))).toBe(true); // risk 3: a person only
    const orders = [...host.querySelectorAll('li')].find((li) => li.textContent!.startsWith('Sales order'))!;
    expect(orders.textContent).toContain('General manager, when one of your approval rules applies');
    expect(orders.textContent).toContain('Who may do one or more of its steps');
    expect(orders.textContent).not.toContain('(only a person)'); // the whole action is a person's: no move is marked apart
    await choose('all');
    expect(host.querySelectorAll('details')).toHaveLength(91);
    expect(host.querySelector('form, button')).toBeNull(); // nothing runs from this page
  });
  it('marks a step of a person inside an action that the assistant may take', async () => {
    const types = [{ label: fixture.tools.types[0]!.label, actions: [{ ...fixture.tools.types[0]!.actions[0]!, assistant: 'does', moves: [{ label: { en: 'Send', ar: 'x' }, person: false }, { label: { en: 'Sign', ar: 'y' }, person: true }] }] }];
    const level = types[0]!.actions[0]!.level;
    serve(ok({ ...fixture.tools, types, total: 1, assistant: 1, levels: [0, 1, 2, 3, 4].map((n) => (n === level ? 1 : 0)) }));
    await mount(<ToolsPage />);
    await choose('all');
    expect(host.querySelector('details')!.textContent).toContain('Sign (only a person)');
    expect(host.querySelector('details')!.textContent).toContain(messages.en.demoTools.says.does);
    expect(messages.en.demoTools.says.does).toContain('Once it has read a record or a document, it is refused, because the step that asks for a yes is not built.');
  });
  it.each([
    ['the counts do not add up', { ...fixture.tools, total: 92 }],
    ['the assistant is given more than its actions say', { ...fixture.tools, assistant: 84 }],
    ['an action names a role that is not there', { ...fixture.tools, roles: fixture.tools.roles.slice(0, 2) }],
    ['the figures of the levels are not those of the list', { ...fixture.tools, levels: [...fixture.tools.levels].reverse() }],
    ['the answer says that a real system is built', { ...fixture.tools, realSystemBuilt: true }],
  ])('draws nothing when %s', async (_, broken) => {
    serve(ok(broken));
    await mount(<ToolsPage />);
    expect(host.querySelectorAll('dl, details')).toHaveLength(0);
  });
});

describe('search as one role', () => {
  const byRole = (_: string, sent: { role?: string; text?: string }): Reply =>
    sent.text === 'zz' ? { status: 409, body: { ok: false, error: { code: 'PRACTICE-SEARCH', message: { en: 'Type more.', ar: 'اكتب المزيد.' } } } }
    : { status: 200, body: sent.text === 'Blue Window' ? fixture.search.nothing : sent.role === 'purchasing' ? fixture.search.purchasing : fixture.search.owner };

  it.each(['en', 'ar'] as const)('starts with an example, and another role sees something else, in %s', async (locale) => {
    const f = serve(byRole);
    await mount(<SearchPage />, locale);
    const example = messages[locale].demoSearch.example;
    expect(host.querySelector('input')!.value).toBe(example);
    expect(JSON.parse(f.mock.calls[0]![1]!.body as string)).toEqual({ role: 'owner', text: example });
    expect(host.querySelectorAll('a[href*="type=customer"]')).toHaveLength(2);
    await choose('purchasing');
    expect(JSON.parse(f.mock.calls[1]![1]!.body as string)).toEqual({ role: 'purchasing', text: example });
    expect(host.querySelectorAll('a[href*="type=customer"]')).toHaveLength(0);
    expect(host.querySelectorAll('a[href*="type=supplier"]')).toHaveLength(1);
  });
  it('sends the words in the body only, and keeps them out of every address and store', async () => {
    const f = serve(byRole);
    await mount(<SearchPage />);
    await choose('purchasing');
    await type('Blue Window');
    expect(f.mock.calls.every(([path]) => path === '/v1/demo/search')).toBe(true);
    expect(JSON.parse(f.mock.calls.at(-1)![1]!.body as string)).toEqual({ role: 'purchasing', text: 'Blue Window' });
    expect(JSON.stringify([{ ...localStorage }, { ...sessionStorage }, document.cookie, window.location.href])).not.toContain('Blue');
    expect(host.textContent).toContain(messages.en.demoSearch.nothing);
  });
  it('says in the words of the service what to change, and drops the old results', async () => {
    serve(byRole);
    await mount(<SearchPage />);
    await type('zz');
    expect(host.querySelector('[role="alert"]')!.textContent).toBe('Type more.');
    expect(host.querySelectorAll('li')).toHaveLength(0);
    expect(await axeClean()).toEqual([]);
  });
  it('says that there may be more when the search stops at 20', async () => {
    const hit = fixture.search.owner.hits[0]!;
    serve(ok({ ...fixture.search.owner, hits: Array.from({ length: 20 }, (_, i) => ({ ...hit, id: `CUST-${i}` })) }));
    await mount(<SearchPage />);
    expect(host.querySelector('[role="status"]')!.textContent).toBe('The first 20 results. Type more of the name to narrow them.');
  });
  it('follows the language until the visitor types, and keeps the chosen role', async () => {
    const f = serve(byRole);
    await mount(<SearchPage />, 'ar');
    const inLanguage = async (locale: Locale) => {
      await act(async () => root!.render(<NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC"><SearchPage /></NextIntlClientProvider>));
      await settle();
    };
    const sent = () => JSON.parse(f.mock.calls.at(-1)![1]!.body as string);
    await choose('purchasing');
    await inLanguage('en');
    expect(host.querySelector('input')!.value).toBe(messages.en.demoSearch.example);
    expect(sent()).toEqual({ role: 'purchasing', text: messages.en.demoSearch.example });
    await type('Blue Window');
    await inLanguage('ar');
    expect(host.querySelector('input')!.value).toBe('Blue Window');
    expect(sent()).toEqual({ role: 'purchasing', text: 'Blue Window' });
  });
  it('drops the old results at once when the language changes the words searched', async () => {
    serve(ok(fixture.search.owner));
    await mount(<SearchPage />, 'ar');
    expect(host.querySelectorAll('li').length).toBeGreaterThan(0);
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(() => {})));
    await act(async () => root!.render(<NextIntlClientProvider locale="en" messages={messages.en} timeZone="UTC"><SearchPage /></NextIntlClientProvider>));
    expect(host.querySelectorAll('li')).toHaveLength(0);
  });
  it('drops the results of the old role at once when the role changes', async () => {
    serve(ok(fixture.search.owner));
    await mount(<SearchPage />);
    expect(host.querySelectorAll('li').length).toBeGreaterThan(0);
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(() => {})));
    await choose('purchasing');
    expect(host.querySelectorAll('li')).toHaveLength(0);
  });
  it.each(['en', 'ar'] as const)('one button searches the same words as the next role, round to the first one again, and keeps its place, in %s', async (locale) => {
    const f = serve(byRole);
    await mount(<SearchPage />, locale);
    const all = fixture.search.owner.roles;
    const button = [...host.querySelectorAll('button')].at(-1)!;
    const name = (n: number) => messages[locale].demoSearch.as.replace('{role}', all[n % all.length]!.label[locale]);
    for (let n = 1; n <= all.length; n += 1) {
      expect(button.textContent).toBe(name(n));
      await act(async () => button.click());
      expect(JSON.parse(f.mock.calls.at(-1)![1]!.body as string)).toEqual({ role: all[n % all.length]!.role, text: messages[locale].demoSearch.example });
      expect(host.querySelector('select')!.value).toBe(all[n % all.length]!.role);
      expect(host.contains(button)).toBe(true); // the keyboard stays where it was
    }
    expect(f.mock.calls).toHaveLength(all.length + 1);
  });
  it('keeps that button, and the keyboard on it, when the words are too short to search', async () => {
    serve(ok(fixture.search.owner));
    await mount(<SearchPage />);
    serve(() => ({ status: 409, body: { ok: false, error: { code: 'PRACTICE-SEARCH', message: { en: 'Type more.', ar: 'اكتب المزيد.' } } } }));
    const button = [...host.querySelectorAll('button')].at(-1)!;
    button.focus();
    await act(async () => button.click());
    await settle();
    expect(host.querySelector('[role="alert"]')!.textContent).toBe('Type more.');
    expect(document.activeElement).toBe(button);
  });
  it('has no such button in a plan with one role', async () => {
    const search = fixture.search.owner;
    serve(ok({ ...search, roles: search.roles.filter((r) => r.role === 'owner') }));
    await mount(<SearchPage />);
    expect(host.querySelector('select')).not.toBeNull();
    expect([...host.querySelectorAll('button')].map((b) => b.textContent)).toEqual([messages.en.demoSearch.send]);
  });
  it('draws nothing of more than twenty results', async () => {
    const hit = fixture.search.owner.hits[0]!;
    serve(ok({ ...fixture.search.owner, hits: Array.from({ length: 21 }, (_, i) => ({ ...hit, id: `CUST-${i}` })) }));
    await mount(<SearchPage />);
    expect(host.querySelectorAll('li')).toHaveLength(0);
  });
  it('writes a code from left to right, apart from the words beside it', async () => {
    serve(ok(fixture.search.owner));
    await mount(<SearchPage />, 'ar');
    expect(host.querySelector('li bdi[dir="ltr"]')!.textContent).toBe(fixture.search.owner.hits[0]!.id);
    expect(host.querySelector('li a bdi')).not.toBeNull();
  });
  it('drops the old results as soon as new words are sent', async () => {
    serve(byRole);
    await mount(<SearchPage />);
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(() => {})));
    await type('Blue Window');
    expect(host.querySelectorAll('li')).toHaveLength(0);
  });
  it('does not draw a late answer of an older search', async () => {
    serve(byRole);
    await mount(<SearchPage />);
    const waiting: Array<(r: Response) => void> = [];
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>((done) => waiting.push(done))));
    await type('Alpha');
    await type('Beta');
    await act(async () => waiting[1]!(new Response(JSON.stringify(fixture.search.nothing), { status: 200 })));
    await settle();
    await act(async () => waiting[0]!(new Response(JSON.stringify({ ...fixture.search.owner, role: 'owner' }), { status: 200 })));
    await settle();
    expect(host.querySelectorAll('li')).toHaveLength(0);
  });
  it.each([
    ['a busy service', 429, { error: { code: 'busy', message: { en: 'Busy. Try again in a moment.', ar: 'x' } } }],
    ['a plan that is refused', 409, { error: { code: 'PRACTICE-PLAN', message: { en: 'This plan cannot be shown.', ar: 'x' } } }],
  ])('does not put the words of %s on the typed text', async (_, status, body) => {
    serve(byRole);
    await mount(<SearchPage />);
    vi.useFakeTimers();
    serve(() => ({ status, body }));
    await act(async () => host.querySelector('form')!.requestSubmit());
    await act(async () => vi.advanceTimersByTimeAsync(10_000));
    vi.useRealTimers();
    expect(host.querySelector('input')!.getAttribute('aria-invalid')).not.toBe('true');
    expect(host.textContent).toContain(body.error.message.en);
  });
  it('draws nothing when the answer is for another role than the one asked for', async () => {
    serve(ok(fixture.search.purchasing));
    await mount(<SearchPage />);
    expect(host.querySelectorAll('li')).toHaveLength(0);
  });
});

describe("the accountant's view", () => {
  it('shows the parts of the plan, read only, and says that nobody signs', async () => {
    const f = serve(ok(fixture.accountant));
    await mount(<AccountantPage />);
    expect(f.mock.calls[0]![0]).toBe('/v1/demo/accountant');
    expect([...host.querySelectorAll('h2')].map((h) => h.textContent)).toEqual(fixture.accountant.sections.map((s) => s.title.en));
    expect(host.textContent).toContain('it is not covered: the part that sends e-invoices is not in our library, and Seshna sends no invoice to a tax authority.');
    expect(host.textContent).toContain('An accountant must sign a company\'s list of accounts before it uses real data.');
    expect(host.textContent).toContain('Total above AED 50,000.00');
    expect(host.textContent).toContain('No answer within 48 hours: it goes to Owner.');
    expect(host.querySelector('form, button, input, textarea, select')).toBeNull();
  });
});

describe('each of the three pages', () => {
  const retryButton = () => [...host.querySelectorAll('button')].find((b) => b.textContent === messages.en.practice.error.retry)!;

  it.each(everyPage.flatMap((page) => (['en', 'ar'] as const).map((locale) => ({ ...page, locale }))))('says after a while that the $name page did not load, in $locale, and offers to try again', async ({ Page, locale }) => {
    vi.useFakeTimers();
    vi.stubGlobal('fetch', vi.fn((_: string, init: RequestInit) => new Promise<Response>((__, fail) => init.signal!.addEventListener('abort', () => fail(new Error('aborted'))))));
    host = document.body.appendChild(document.createElement('main'));
    root = createRoot(host);
    await act(async () => root!.render(<NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC"><Page /></NextIntlClientProvider>));
    await act(async () => vi.advanceTimersByTimeAsync(WAIT_MS - 1));
    expect([...host.querySelectorAll('button')].map((b) => b.textContent)).not.toContain(messages[locale].practice.error.retry);
    await act(async () => vi.advanceTimersByTimeAsync(1));
    vi.useRealTimers();
    expect(host.textContent).toContain(messages[locale].practice.error.title);
    expect([...host.querySelectorAll('button')].map((b) => b.textContent)).toContain(messages[locale].practice.error.retry);
    expect(host.textContent).not.toContain(messages[locale].practice.slow);
  });
  const sent = () => {
    const html = document.createElement('div');
    html.innerHTML = renderToString(<SlowNote />);
    return html;
  };
  it('has in every page as it is sent, before any script, a way out of "Preparing…" in both languages', () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1');
    const html = sent();
    expect(html.firstElementChild!.getAttribute('role')).toBe('status');
    for (const l of ['ar', 'en'] as const) {
      const note = html.querySelector(`[role="status"] p[lang="${l}"]`)!;
      expect(note.textContent).toBe(`${messages[l].practice.slow} ${messages[l].practice.error.retry}`);
      expect(note.querySelector('a')!.getAttribute('href')).toBe('');
    }
  });
  it('is put once into the layout that every page shares, outside all that waits for a script', () => {
    const body = (RootLayout({ children: null }).props.children as ReactElement<{ children: ReactElement[] }>[])[1]!;
    expect(body.props.children.map((c) => c.type)).toEqual([Providers, SlowNote]);
  });
  it('goes as soon as scripts run', async () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1');
    host = document.body.appendChild(document.createElement('div'));
    root = createRoot(host);
    await act(async () => root!.render(<SlowNote />));
    expect(host.innerHTML).toBe('');
  });
  it('is not there at all without the demo switch', () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    expect(sent().innerHTML).toBe('');
  });
  it('shows that way out only after the limit of the page itself, and in the language of the reader', () => {
    const css = readFileSync(`${__dirname}/SlowNote.module.css`, 'utf8');
    const after = Number(/animation: reveal 0s linear (\d+)s forwards/.exec(css)![1]);
    expect(css).toMatch(/\.slow \{[^}]*visibility: hidden;/);
    expect(css).toMatch(/\.slow \{[^}]*position: fixed;[^}]*inset-block-end: 0;/);
    expect(css).toMatch(/@keyframes reveal \{\s*to \{\s*visibility: visible;/);
    expect(after * 1000).toBeGreaterThan(WAIT_MS);
    expect(after).toBeLessThanOrEqual(30);
    expect(css).toMatch(/\.slow \[lang='en'\],\s*:global\(html\[lang='en'\]\) \.slow \[lang='ar'\] \{\s*display: none;/);
    expect(css).toMatch(/:global\(html\[lang='en'\]\) \.slow \[lang='en'\] \{\s*display: block;/);
  });
  it('gives each try its whole time: the waits for a busy service do not cut the page off', async () => {
    vi.useFakeTimers();
    let tries = 0;
    // A plain answer: a real Response is read through a stream, which the faked clock does not drive.
    const reply = (status: number, body: unknown) => {
      const res = { status, headers: new Headers(), json: async () => body, clone: () => res } as unknown as Response;
      return res;
    };
    vi.stubGlobal('fetch', vi.fn((_: string, init: RequestInit) => {
      const busy = ++tries < 3;
      return new Promise<Response>((answer, fail) => {
        const after = setTimeout(() => answer(reply(busy ? 429 : 200, busy ? { error: { code: 'busy' } } : fixture.tools)), WAIT_MS - 1000);
        init.signal!.addEventListener('abort', () => (clearTimeout(after), fail(new Error('aborted'))));
      });
    }));
    host = document.body.appendChild(document.createElement('main'));
    root = createRoot(host);
    await act(async () => root!.render(<NextIntlClientProvider locale="en" messages={messages.en} timeZone="UTC"><ToolsPage /></NextIntlClientProvider>));
    await act(async () => vi.advanceTimersByTimeAsync(3 * WAIT_MS + BUSY_GAPS[0]! + BUSY_GAPS[1]!));
    vi.useRealTimers();
    await settle();
    expect(tries).toBe(3);
    expect(host.textContent).not.toContain(messages.en.practice.error.title);
    expect(host.querySelectorAll('details').length).toBeGreaterThan(0);
  });
  it.each(everyPage)('keeps the keyboard on the heading of the $name page after "Try again"', async ({ Page }) => {
    serve(() => ({ status: 500, body: null }));
    await mount(<Page />);
    retryButton().focus();
    await act(async () => retryButton().click());
    await settle();
    expect(document.activeElement).toBe(host.querySelector('h1'));
  });
  it.each(['en', 'ar'] as const)('says once that the company is made up, in %s', async (locale) => {
    const sentence = { en: 'The company in this demo is made up.', ar: 'الشركة في هذا العرض وهمية.' }[locale];
    const word = { en: /made[- ]up/gi, ar: /وهمي/g }[locale];
    for (const [Page, body] of [[ToolsPage, fixture.tools], [AccountantPage, fixture.accountant]] as const) {
      serve(ok(body));
      await mount(<Page />, locale);
      expect(host.textContent!.split(sentence)).toHaveLength(2);
      expect(host.textContent!.match(word)).toHaveLength(1);
      act(() => root!.unmount());
      root = null;
      document.body.innerHTML = '';
    }
    serve(ok(fixture.search.owner));
    await mount(<SearchPage />, locale);
    expect(messages[locale].demoSearch.intro).toMatch({ en: /made-up/, ar: /التجريبية/ }[locale]);
  });
  it.each(['en', 'ar'] as const)('promises on no row that the assistant asks for a yes, in %s', async (locale) => {
    const all = fixture.tools.types.flatMap((t) => t.actions);
    const unasked = all.filter((a) => a.notAsked).length;
    expect(unasked).toBeGreaterThan(0);
    expect(all.filter((a) => a.assistant === 'asks' && !a.notAsked)).toEqual([]); // every one that asks is refused
    serve(ok(fixture.tools));
    await mount(<ToolsPage />, locale);
    const words = messages[locale].demoTools;
    expect(host.textContent).toContain(words.notAsked.replace('{count}', String(unasked)));
    await choose('all');
    for (const d of host.querySelectorAll('details')) d.open = true;
    expect(host.textContent!.split(words.says.asksNotAsked)).toHaveLength(unasked + 1);
    for (const said of Object.values(words.says)) expect(said).not.toMatch(/asks that person|may prepare|confirms|يسأل هذا الشخص|يؤكده/);
  });
  it('has the rule for the accountant, not a fact about one', async () => {
    serve(ok(fixture.accountant));
    await mount(<AccountantPage />);
    expect(host.textContent).toContain('These values come from the plan you approved, and no accountant has checked them. An accountant must check and sign a company\'s tax and account settings before it uses real data. In this demo nobody signs.');
    for (const d of host.querySelectorAll('details')) d.open = true;
    expect(host.textContent).toContain('Who approves, in order');
  });
  it.each([
    ['tools', 'en', 'Actions'],
    ['search', 'en', 'Search'],
    ['accountant', 'ar', 'لمحاسبك'],
  ] as const)('names the browser tab of /%s/ in %s', async (route, locale, title) => {
    path.now = `/${route}/`;
    await mount(<RouteTitle />, locale);
    expect(document.title.startsWith(`${title} | `)).toBe(true);
  });
});

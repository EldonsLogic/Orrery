// @vitest-environment jsdom
// WEB-062: the online demo's pages of made-up examples, and its notifications page. No request leaves the test: the
// practice company is the fixture of components/practice (real output of services/studio/practice).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, type ReactElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import axe from 'axe-core';
import { messages, type Locale } from '../../i18n';
import ConnectionsPage from '../../app/(app)/connections/page';
import DocumentsPage from '../../app/(app)/documents/page';
import FilesPage from '../../app/(app)/files/page';
import MemoryPage from '../../app/(app)/memory/page';
import NotificationsPage from '../../app/(app)/notifications/page';
import ControlsPage from '../../app/(staff)/console/controls/page';
import { connections, controls, documents, files, memory, readConnections, readControls, readDocuments, readFiles, readMemory } from '../../samples/samples';
import built from '../practice/fixture.json';
import { Connections, Controls, Memory } from './Cases';
import { DocumentSamples } from './DocumentSamples';
import { FileCheck } from './FileCheck';

const fixture = { ...built, held: built.held.map((h) => ({ ...h, against: null as string | null })), vatRegistered: true, approved: [] as string[] };

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
vi.mock('next/navigation', () => ({
  notFound: () => {
    throw new Error('not found');
  },
}));

const PAGES = {
  documents: ['demoDocuments', DocumentsPage],
  files: ['demoFiles', FilesPage],
  notifications: ['demoNotifications', NotificationsPage],
  connections: ['demoConnections', ConnectionsPage],
  memory: ['demoMemory', MemoryPage],
  controls: ['demoControls', ControlsPage],
} as const;

let root: Root | null = null;
let host: HTMLElement;
const replace = vi.fn();
const answers = (...all: Array<[number, unknown]>) => {
  let i = 0;
  const f = vi.fn(async () => {
    const [status, body] = all[Math.min(i++, all.length - 1)]!;
    return new Response(JSON.stringify(body), { status });
  });
  vi.stubGlobal('fetch', f);
  return f;
};
const settle = () => act(async () => new Promise((r) => setTimeout(r, 0)));
async function mount(element: ReactElement, locale: Locale = 'en') {
  act(() => root?.unmount());
  document.body.innerHTML = '';
  host = document.body.appendChild(document.createElement('main'));
  root = createRoot(host);
  await act(async () =>
    root!.render(
      <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
        {element}
      </NextIntlClientProvider>,
    ),
  );
  await settle();
  return host;
}
const axeClean = async () =>
  (await axe.run(document.body, { iframes: false, runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] }, rules: { 'color-contrast': { enabled: false } } })).violations.map((v) => v.id);
const select = () => host.querySelector('select')!;
const values = () => [...select().options].map((o) => o.value);
const choose = (value: string) =>
  act(() => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')!.set!.call(select(), value);
    select().dispatchEvent(new Event('change', { bubbles: true }));
  });
const button = (name: string) => [...host.querySelectorAll('button')].find((b) => (b.getAttribute('aria-label') ?? b.textContent) === name)!;
const text = () => host.textContent ?? '';

beforeEach(() => {
  vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1');
  replace.mockReset();
  answers([200, fixture]);
});
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.innerHTML = '';
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe.each(Object.entries(PAGES))('the %s page', (_path, [block, Page]) => {
  it.each(['en', 'ar'] as const)('has one headline and passes axe (%s)', async (locale) => {
    await mount(<Page />, locale);
    expect([...host.querySelectorAll('h1')].map((h) => h.textContent)).toEqual([messages[locale][block].title]);
    expect(await axeClean()).toEqual([]);
  });
  it('is worked with native controls, all reachable by keyboard', async () => {
    await mount(<Page />);
    expect(host.querySelectorAll('select, button').length).toBeGreaterThan(0);
    expect(host.querySelectorAll('[onclick], [role="button"], [tabindex="-1"]:not(h2)')).toHaveLength(0);
  });
  it('is not there without the demo switch', () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    expect(() => Page()).toThrow('not found');
  });
});

it('says live, connected, sent or saved only to say that it is not so', () => {
  const blocks = Object.values(PAGES).map(([block]) => Object.values(messages.en[block]) as string[]);
  const sentences = blocks.flat().flatMap((s) => s.split(/(?<=\.)\s+/));
  expect(sentences.filter((s) => /\b(live|connected|sent|saved)\b/i.test(s))).toEqual([
    'This example was not sent to a tax authority.',
    'A reader for Odoo is built and tested on made-up data; no Odoo system is connected here.',
    'No WhatsApp, SMS or email account is connected here.',
  ]);
});

describe('the example files', () => {
  it.each([
    [readDocuments, documents],
    [readFiles, files],
    [readConnections, connections],
    [readMemory, memory],
    [readControls, controls],
  ] as const)('are drawn only with their whole shape (%#)', (read, data) => {
    expect(data).not.toBeNull();
    expect(read({})).toBeNull();
    expect(read(Object.fromEntries(Object.keys(data!).map((k) => [k, null])))).toBeNull();
  });
  it.each([DocumentSamples, FileCheck, Connections, Memory, Controls])('that do not have it give a plain sentence (%#)', async (Page) => {
    await mount(<Page data={null} />);
    expect(text()).toContain('This example could not be shown.');
    expect(host.querySelectorAll('select, iframe, table')).toHaveLength(0);
  });
});

describe('tax invoice and receipt', () => {
  it('shows one document in a frame that runs nothing, and another when another is chosen', async () => {
    await mount(<DocumentSamples />);
    const frame = () => host.querySelector('iframe')!;
    expect(frame().getAttribute('sandbox')).toBe('');
    // The product's own document, with only a margin above and below it on screen.
    const shown = (html: string) => expect(frame().getAttribute('srcdoc')!.replace(/<style>@media screen[^<]*<\/style>/, '')).toBe(html);
    shown(documents!.saudi.html);
    expect(frame().getAttribute('srcdoc')).toContain('body{padding-block:14mm}');
    const paper = host.querySelector<HTMLElement>('[role="region"]')!; // scrolls sideways on a phone, by keyboard too
    expect(paper.tabIndex).toBe(0);
    expect(paper.getAttribute('aria-label')).toBe(frame().title);
    expect(frame().title).toBe('The document: Tax invoice, Saudi Arabia');
    expect(host.querySelector('dl')!.textContent).toContain(documents!.saudi.qr!.vatNumber);
    choose('uae');
    shown(documents!.uae.html);
    expect(host.querySelector('dl')).toBeNull();
    choose('receipt');
    shown(documents!.receipt.html);
  });
});

describe('bring your files', () => {
  it('counts the rows, opens a stopped one and filters', async () => {
    await mount(<FileCheck />);
    expect(text()).toContain('Ready: 3. Needs your answer: 4. Stopped: 3.');
    const why = () => host.querySelector('[role="status"]')!.textContent;
    expect(why()).toContain('This row is in the file twice.');
    expect(button('Stopped: row 11').children.length).toBe(1); // an icon and the words: no chip inside the button
    expect(button('Stopped: row 11').querySelector('svg')).not.toBeNull();
    act(() => button('Stopped: row 11').click());
    expect(why()).toContain('The file says 150.00. Quantity times price is 105.00.');
    expect(why()).toContain('It does not go in.');
    act(() => button('Needs your answer: row 4').click());
    expect(why()).toContain('شركة الأفق and شركه الافق');
    choose('ready');
    expect(host.querySelectorAll('tbody tr')).toHaveLength(3);
    expect(why()).toBe('');
    choose('ask');
    expect(host.querySelectorAll('tbody tr')).toHaveLength(4);
    expect(why()).toContain('one customer spelled two ways');
    expect(host.querySelector('a[href^="/records/customer"]')).not.toBeNull();
  });
});

describe('notifications', () => {
  const items = () => host.querySelectorAll('li').length;
  const approvedOne = { ...fixture, held: fixture.held.slice(1), approved: [fixture.held[0]!.id] };

  it('lists what waits, and one fewer after an approval', async () => {
    const f = answers([200, fixture], [200, approvedOne]);
    await mount(<NotificationsPage />);
    expect(items()).toBe(15);
    expect(text()).toContain('15 items need your approval.');
    expect(host.querySelector('a[href^="/approvals"]')).not.toBeNull();
    await act(async () => button('Check again').click());
    await settle();
    expect(f).toHaveBeenCalledTimes(2);
    expect(items()).toBe(14);
    expect(text()).toContain('You have approved 1 item so far.');
  });
  it('shows one kind when it is chosen', async () => {
    await mount(<NotificationsPage />);
    const kind = values()[1]!;
    choose(kind);
    expect(items()).toBe(fixture.held.filter((h) => h.kind === kind).length);
  });
  it('says that nothing waits', async () => {
    answers([200, { ...fixture, held: [], approved: fixture.held.map((h) => h.id) }]);
    await mount(<NotificationsPage />);
    expect(items()).toBe(0);
    expect(text()).toContain('Nothing is waiting for a person.');
    expect(host.querySelector('select')).toBeNull();
  });
  it('says why there is no list when the plan is not approved, and sends a signed-out visitor to the sign-in', async () => {
    answers([409, { error: { code: 'not_approved' } }]);
    await mount(<NotificationsPage />);
    expect(text()).toContain(messages.en.practice.notApproved.text);
    answers([409, { ok: false, error: { code: 'PRACTICE-PLAN', message: { en: 'No', ar: 'لا' } } }]);
    await mount(<NotificationsPage />);
    expect(text()).toContain(messages.en.practice.refused.title);
    vi.stubGlobal('location', { ...window.location, replace });
    answers([401, { error: { code: 'signed_out' } }]);
    await mount(<NotificationsPage />);
    expect(replace).toHaveBeenCalledWith('/demo/');
  });
});

describe('the cases', () => {
  const did = () => host.querySelector('[role="status"]')!.textContent;

  it('say for each message whether it may go out, and why', async () => {
    await mount(<Connections />);
    expect(values()).toEqual(['invoice', 'reply', 'neverAgreed', 'askedToStop', 'lateReply', 'link']);
    expect(did()).toContain('This person has not agreed to receive messages here.');
    choose('invoice');
    expect(did()).toContain('This message may go out.');
    choose('lateReply');
    expect(did()).toContain('The time for a free reply is over.');
    choose('askedToStop');
    expect(did()).toContain('This person stopped messages on this channel.');
  });
  it('give a plain sentence for a code the page does not know', async () => {
    await mount(<Connections data={{ cases: [{ id: 'new', channel: 'email', outcome: 'refused', code: 'EML-999' }] }} />);
    expect(did()).toContain('The check did not let it through.');
    expect(text()).not.toContain('EML-999');
  });
  it('show a message before and after masking, and what the memory did with each note', async () => {
    await mount(<Memory />);
    expect(text()).toContain('+971 50 123 4567');
    const note = 'The assistant in this demo keeps no such notes.';
    expect(text()).not.toContain(note);
    expect([...host.querySelectorAll('[role="status"] bdi')].map((b) => b.textContent)).toEqual(['[pd:phone]', '[pd:email]', '[pd:iban]']);
    choose('document');
    expect(did()).toContain('Set aside.');
    expect(text()).toContain(note);
    choose('password');
    expect(did()).toContain('Refused: it looks like a password.');
    expect(text()).toContain('The note is not shown here.');
  });
  it('open the message of the page language, also after the language changes', async () => {
    await mount(<Memory />, 'ar');
    expect(select().value).toBe('ar');
    await act(async () =>
      root!.render(
        <NextIntlClientProvider locale="en" messages={messages.en} timeZone="UTC">
          <Memory />
        </NextIntlClientProvider>,
      ),
    );
    expect(select().value).toBe('en');
  });
  it('show each control stopping something', async () => {
    await mount(<Controls />);
    expect(text()).toContain('100,000');
    expect(did()).toContain('refused before it ran');
    choose('audit');
    expect(text()).toContain('An invoice was approved, changed to: An invoice was deleted');
    choose('switch');
    expect(did()).toContain('Company 2: on, then off');
    choose('usage');
    expect(did()).toContain('none of them was counted');
  });
});

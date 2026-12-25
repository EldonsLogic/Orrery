// @vitest-environment jsdom
// WEB-062: the online demo's pages of made-up examples, and its notifications page. No request leaves the test: the
// practice company is the fixture of components/practice (real output of services/studio/practice).
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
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

it.each([
  ['en', /\b(live|connected|sent|saved|works?|cleared|filed)\b/i, [
    'This example was not sent to a tax authority.',
    'A reader for Odoo is built and tested on made-up data; no Odoo system is connected here.',
    'No WhatsApp, SMS or email account is connected here.',
    'It works by pattern: a name stays, and an unusual number can be missed.',
  ]],
  ['ar', /متصل|أُرسل|يُرسل|محفوظ|يعمل|مباشر|معتمد|مُقدَّم/, [
    'لم يُرسل هذا المثال إلى أي هيئة ضريبية.',
    'قارئ نظام Odoo مبني ومختبَر ببيانات وهمية، ولا يوجد نظام Odoo متصل هنا.',
    'هذه رسائل وهمية جرت في بيئة اختبار، ولا يوجد هنا أي حساب متصل للواتساب أو الرسائل القصيرة أو البريد.',
    'استخدم قالبًا معتمدًا.',
    'يعمل ذلك وفق أنماط: يبقى الاسم كما هو، وقد يفوته رقم غير مألوف الشكل.',
    'محفوظ',
    'محفوظ لهذا المستخدم فقط.',
  ]],
] as const)('says working, connected, sent, saved or cleared only in these sentences (%s)', (locale, words, allowed) => {
  const blocks = Object.values(PAGES).map(([block]) => Object.values(messages[locale][block]) as string[]);
  const sentences = blocks.flat().flatMap((s) => s.split(/(?<=\.)\s+/));
  expect(sentences.filter((s) => words.test(s))).toEqual(allowed);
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
  const frame = () => host.querySelector('iframe')!;
  const doc = () => new DOMParser().parseFromString(frame().getAttribute('srcdoc')!, 'text/html');
  const { saudi, receipt } = documents!;

  it('shows one document in a frame that runs nothing, and another when another is chosen', async () => {
    await mount(<DocumentSamples />);
    expect(frame().getAttribute('sandbox')).toBe('');
    // The product's own document; on screen a margin above and below it, and the band that marks it as an example.
    const shown = (html: string) => expect(frame().getAttribute('srcdoc')!.replace(/<style>[^<]*sample-band[^<]*<\/style>/, '').replace(/<div class="sample-band[\s\S]*?<\/div>/g, '')).toBe(html);
    shown(saudi.html);
    expect(frame().getAttribute('srcdoc')).toContain('body{padding-block:8mm}');
    const paper = host.querySelector<HTMLElement>('[role="region"]')!; // scrolls sideways on a phone, by keyboard too
    expect(paper.tabIndex).toBe(0);
    expect(paper.dir).toBe('rtl'); // the paper reads from the right, so a phone opens on its title and totals
    expect(paper.getAttribute('aria-label')).toBe(frame().title);
    expect(frame().title).toBe('The document: Tax invoice, Saudi Arabia');
    expect(host.querySelector('dl')!.textContent).toContain(saudi.qr!.vatNumber);
    expect(host.querySelector('dl')!.parentElement!.textContent).toContain('This is the phase 1 QR code of the Saudi e-invoicing rules.');
    choose('receipt');
    shown(receipt.html);
    expect(host.querySelector('dl')).toBeNull();
  });

  it.each(['en', 'ar'] as const)('carries the band inside the page of each document and again at its QR code or total, on screen and in print (%s)', async (locale) => {
    await mount(<DocumentSamples />, locale);
    for (const kind of values()) {
      choose(kind);
      const shown = doc();
      const bands = [...shown.querySelectorAll('.sample-band')];
      expect(bands).toHaveLength(2);
      for (const band of bands) {
        expect(band.getAttribute('role')).toBe('note');
        expect([...band.querySelectorAll('p')].map((p) => [p.lang, p.dir, p.textContent])).toEqual([
          ['ar', 'rtl', 'مثال، ليست وثيقة ضريبية صالحة'],
          ['en', 'ltr', 'Example, not a valid tax document'],
        ]);
      }
      const [top, short] = bands as [Element, Element];
      expect(shown.querySelector('.document-page')!.firstElementChild).toBe(top); // a picture cut to the page keeps it
      // Directly under the QR code, outside its quiet zone; where there is no code, directly under the total.
      expect(short.previousElementSibling!.className).toBe(kind === 'saudi' ? 'qr-clear-zone' : 'totals-table');
      expect(short.closest(kind === 'saudi' ? '.qr-panel' : '.summary-totals-cell')).not.toBeNull();
      const css = [...shown.querySelectorAll('style')].map((e) => e.textContent!).find((c) => c.includes('.sample-band'))!;
      expect(css.split('@media screen')[0]).toContain('.sample-band{'); // outside the screen rules, so it prints too
      expect(css).not.toMatch(/#[0-9a-f]{3}|rgb|display:\s*none|position:|[^-](left|right):/i);
    }
  });

  it('offers only the documents the samples hold, without a word about one they do not', async () => {
    await mount(<DocumentSamples data={{ saudi, receipt }} />);
    expect(values()).toEqual(['saudi', 'receipt']);
    expect(text()).not.toMatch(/UAE|Emirates/);
    await mount(<DocumentSamples data={{ saudi, uae: saudi, receipt }} />);
    expect(values()).toEqual(['saudi', 'uae', 'receipt']);
    choose('uae');
    expect(doc().querySelector('.sample-band')).not.toBeNull();
  });

  it.each([
    ['en', 'Preview: these examples were made in a test. A native Arabic reader has not checked the wording. This example was not sent to a tax authority.'],
    ['ar', 'معاينة: أُعدّت هذه الأمثلة في اختبار. لم يراجع قارئ لغته الأم العربية صياغتها. لم يُرسل هذا المثال إلى أي هيئة ضريبية.'],
  ] as const)('says above the document that it was made in a test (%s)', async (locale, note) => {
    await mount(<DocumentSamples />, locale);
    const p = [...host.querySelectorAll('p')].find((e) => e.textContent === note)!;
    expect(p.compareDocumentPosition(frame()) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it.each([
    ['en', 'Full size', 'Fit the screen', 'The page is wider than the screen: move it sideways.'],
    ['ar', 'الحجم الكامل', 'ملاءمة الشاشة', 'الصفحة أعرض من الشاشة: حرّكها أفقيًا.'],
  ] as const)('fits a phone as a whole, and opens at full size (%s)', async (locale, full, fit, sideways) => {
    let width = 360;
    let tell = () => {};
    vi.stubGlobal('ResizeObserver', class {
      constructor(f: (all: unknown[]) => void) { tell = () => f([{ contentRect: { width } }]); }
      observe() { tell(); }
      disconnect() {}
    });
    await mount(<DocumentSamples />, locale);
    const paper = host.querySelector<HTMLElement>('[role="region"]')!;
    const frame = host.querySelector('iframe')!;
    const sheet = readFileSync(join(__dirname, 'Samples.module.css'), 'utf8').match(/\.sheet \{[^}]*?block-size: (\d+)px/)!;
    expect([frame.style.transform, paper.style.blockSize]).toEqual(['scale(0.5)', `${Number(sheet[1]) / 2}px`]); // the whole page, half as large
    const banded = () => doc().querySelector('.document-page')!.firstElementChild!.className === 'sample-band';
    expect(banded()).toBe(true);
    expect(text()).not.toContain(sideways);
    const button = [...host.querySelectorAll('button')].find((b) => b.textContent === full)!;
    act(() => button.click());
    expect([frame.style.transform, paper.style.blockSize, button.textContent]).toEqual(['', '', fit]);
    expect(banded()).toBe(true);
    expect(text()).toContain(sideways);
    expect(paper.tabIndex).toBe(0); // the arrow keys move it
    act(() => button.click());
    expect(frame.style.transform).toBe('scale(0.5)');
    width = 794;
    act(() => tell());
    expect([frame.style.transform, host.querySelectorAll('button').length]).toEqual(['', 0]); // a wide screen shows it as it is
  });
});

describe('bring your files', () => {
  it('counts the rows, opens a stopped one and filters', async () => {
    await mount(<FileCheck />);
    expect(text()).toContain('Ready: 3. Needs your answer: 2. Stopped: 5.');
    const why = () => host.querySelector('[role="status"]')!.textContent;
    expect(why()).toContain('This row is in the file twice.');
    expect(button('Stopped: row 11').children.length).toBe(1); // an icon and the words: no chip inside the button
    expect(button('Stopped: row 11').querySelector('svg')).not.toBeNull();
    act(() => button('Stopped: row 11').click());
    expect(why()).toContain('The file says 150.00. Quantity times price is 105.00.');
    expect(why()).toContain('The file goes in only after this row is corrected or taken out.');
    act(() => button('Needs your answer: row 4').click());
    expect(why()).toContain('شركة الأفق and شركه الافق');
    expect(why()).toContain('It waits for your answer before it goes in.');
    for (const row of [9, 10]) { // a Hijri date and another currency: held, and the import takes no answer for either
      act(() => button(`Stopped: row ${row}`).click());
      expect(why()).toContain('The file goes in only after this row is corrected or taken out.');
    }
    act(() => button('Needs your answer: row 4').click());
    choose('ready');
    expect(host.querySelectorAll('tbody tr')).toHaveLength(3);
    expect(why()).toBe('');
    choose('ask');
    expect(host.querySelectorAll('tbody tr')).toHaveLength(2);
    expect(why()).toContain('one customer spelled two ways');
    expect(host.querySelector('a[href^="/records"][href$="?type=customer"]')).not.toBeNull();
  });
  it.each([['en', 'Date'], ['ar', 'التاريخ']] as const)('shows the date of each row, so the Hijri one can be seen (%s)', async (locale, header) => {
    await mount(<FileCheck />, locale);
    expect([...host.querySelectorAll('thead th')].map((th) => th.textContent)).toContain(header);
    expect(host.querySelector('tbody')!.textContent).toContain('1448-04-28');
    expect([...host.querySelectorAll('tbody bdi')].map((x) => x.textContent)).toContain('SAR 150.00');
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
  it('keeps the focus on "Check again" while it reads, and says the new count aloud', async () => {
    const f = answers([200, fixture], [200, approvedOne]);
    await mount(<NotificationsPage />);
    const again = button('Check again');
    let done!: () => void;
    f.mockImplementationOnce(() => new Promise<Response>((r) => (done = () => r(new Response(JSON.stringify(approvedOne))))));
    again.focus();
    await act(async () => again.click());
    expect(document.activeElement).toBe(again);
    const status = host.querySelector('[role="status"]')!;
    await act(async () => done());
    await settle();
    expect(document.activeElement).toBe(again);
    expect(status.isConnected && status.textContent).toContain('14 items need your approval.');
  });
  it.each(['en', 'ar'] as const)('leaves it to the line above to say whose records these are (%s)', async (locale) => {
    await mount(<NotificationsPage />, locale);
    expect(items()).toBe(15);
    expect(text()).not.toContain(fixture.notices.company[locale]);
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
    expect(did()).toContain('This person has not agreed to get messages like this one.');
    expect(text()).toContain('The message');
    choose('invoice');
    expect(did()).toContain('This message may go out.');
    choose('lateReply');
    expect(did()).toContain('More than 24 hours have passed');
    choose('askedToStop');
    expect(did()).toContain('This person asked not to get messages like this one.');
  });
  it('give a plain sentence for a code the page does not know', async () => {
    await mount(<Connections data={{ cases: [{ id: 'new', channel: 'email', outcome: 'refused', code: 'EML-999' }] }} />);
    expect(did()).toContain('The check did not let it through.');
    expect(text()).not.toContain('EML-999');
  });
  it('show a message before and after masking, and what the memory did with each note', async () => {
    await mount(<Memory />);
    expect(text()).toContain('+971 000 000 0012'); // a number nobody can have
    expect(text()).toContain('This message is made up.');
    expect(text()).toContain('In this message the phone number, the email address and the IBAN are replaced.');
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
  it.each([
    ['en', 'The lasting audit log, the feature switch and the plan limits are not in use.'],
    ['ar', 'أما سجل التدقيق الدائم ومفتاح الميزة وحدود الباقات فليست قيد الاستخدام.'],
  ] as const)('name what is not in use (%s)', async (locale, words) => {
    await mount(<Controls />, locale);
    expect(text()).toContain(words);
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

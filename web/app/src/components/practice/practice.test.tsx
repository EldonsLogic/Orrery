// @vitest-environment jsdom
// WEB-062: the practice company page of the online judge demo. The service is a fake; no request leaves the test. The two
// fixtures are real output of services/studio/practice (QA-009, 4a4bc8d10) for the two-branch UAE sample plan and its
// sample month: fixture.json is practise(), fixture-released.json is release() of every posting, so the three orders wait.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import axe from 'axe-core';
import { messages, type Locale } from '../../i18n';
import PracticePage from '../../app/(app)/practice/page';
import { PracticeScreen } from './PracticeScreen';
import { readPractice } from './port';
import built from './fixture.json';
import released from './fixture-released.json';

// The service adds these two to practise().
const fixture = { ...built, held: built.held.map((h) => ({ ...h, against: null as string | null })), vatRegistered: true, approved: [] as string[] };

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
vi.mock('next/navigation', () => ({
  notFound: () => {
    throw new Error('not found');
  },
}));

let root: Root | null = null;
let host: HTMLElement;
let reduced = true;
const replace = vi.fn();
const answer = (status: number, body: unknown) => {
  const f = vi.fn(async () => new Response(typeof body === 'string' ? body : JSON.stringify(body), { status }));
  vi.stubGlobal('fetch', f);
  return f;
};
const changed = (edit: (d: typeof fixture) => void) => {
  const d = structuredClone(fixture);
  edit(d);
  return d;
};
async function mount(locale: Locale = 'en') {
  act(() => root?.unmount());
  document.body.innerHTML = '';
  host = document.body.appendChild(document.createElement('main'));
  root = createRoot(host);
  await act(async () =>
    root!.render(
      <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
        <PracticeScreen />
      </NextIntlClientProvider>,
    ),
  );
  await act(async () => new Promise((r) => setTimeout(r, 0)));
  return host;
}
const axeClean = async () =>
  (await axe.run(document.body, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] }, rules: { 'color-contrast': { enabled: false } } })).violations.map((v) => v.id);
const headings = () => [...host.querySelectorAll('h1, h2')].map((h) => h.textContent);
const waiting = () => host.querySelectorAll('[data-waiting]').length;

beforeEach(() => {
  reduced = true;
  window.localStorage.clear();
  vi.stubGlobal('matchMedia', (q: string) => ({ matches: reduced && q.includes('reduce'), addEventListener: () => undefined, removeEventListener: () => undefined }));
  replace.mockReset();
});
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.innerHTML = '';
  vi.useRealTimers();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe('the request', () => {
  it('asks the same origin with the session cookie', async () => {
    const f = answer(200, fixture);
    expect((await readPractice()).kind).toBe('ready');
    expect(f).toHaveBeenCalledWith('/v1/demo/practice', expect.objectContaining({ credentials: 'same-origin', cache: 'no-store', redirect: 'error' }));
  });
  it.each([
    ['not approved', 409, { error: { code: 'not_approved' } }, 'notApproved'],
    ['refused plan', 409, { ok: false, error: { code: 'PRACTICE-PLAN', message: { en: 'No', ar: 'لا' } } }, 'refused'],
    ['refused elsewhere', 422, { error: { code: 'x', message: { en: 'No', ar: 'لا' } } }, 'refused'],
    ['signed out', 401, { error: { code: 'signed_out' } }, 'signedOut'],
    ['server error', 500, { error: { code: 'internal_error' } }, 'error'],
    ['not an answer', 200, '<html>', 'error'],
    ['claims a real build', 200, changed((d) => void (d.realSystemBuilt = true)), 'error'],
    ['does not say stand-in', 200, changed((d) => void delete (d as Partial<typeof d>).standIn), 'error'],
    ['an amount that is a number', 200, changed((d) => void ((d.held[0] as { amount: unknown }).amount = 2845.8)), 'error'],
    ['a yes that is a word', 200, { ...fixture, vatRegistered: 'yes' }, 'error'],
    ['a count of the build that is not the length of its list', 200, { ...fixture, build: { ...fixture.build, steps: [{ ...fixture.build.steps[0]!, count: 2, names: { en: ['One', 'Two'], ar: ['واحد'] } }] } }, 'error'],
    ['a sum that is no amount', 200, { ...fixture, month: { ...fixture.month, owed: { sum: '1.00', less: 'much', rest: '1.00' } } }, 'error'],
    ['a part missing', 200, changed((d) => void delete (d as Partial<typeof d>).month), 'error'],
  ] as const)('reads %s', async (_name, status, body, kind) => {
    answer(status, body);
    expect((await readPractice()).kind).toBe(kind);
  });
});

describe('the states', () => {
  it('shows that it is loading, under its own heading', async () => {
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(() => undefined)));
    for (const locale of ['en', 'ar'] as const) {
      await mount(locale);
      expect(headings()).toEqual([messages[locale].practice.title]);
      expect(host.querySelector('[role="status"]')!.textContent).toContain(messages[locale].practice.loading);
      expect(await axeClean()).toEqual([]);
    }
  });
  it.each(['en', 'ar'] as const)('says that the copy is made only when it is (%s)', async (locale) => {
    const made = messages[locale].practice.intro;
    answer(409, { error: { code: 'not_approved' } });
    await mount(locale);
    expect(host.textContent).not.toContain(made);
    answer(200, fixture);
    await mount(locale);
    expect(host.textContent).toContain(made);
  });
  it.each(['en', 'ar'] as const)('says to approve first, with the way there (%s)', async (locale) => {
    answer(409, { error: { code: 'not_approved' } });
    await mount(locale);
    const m = messages[locale].practice.notApproved;
    expect(host.textContent).toContain(m.text);
    // an approved plan with a question open in the chat has no practice company either
    for (const words of { en: ['Approve your plan first', 'the open question in the chat'], ar: ['اعتمد خطتك أولًا', 'السؤال المفتوح في المحادثة'] }[locale]) expect(host.textContent).toContain(words);
    const link = host.querySelector('a')!;
    expect(link.textContent).toBe(m.link);
    expect(link.getAttribute('href')).toMatch(/^\/approval\/?$/);
    expect(await axeClean()).toEqual([]);
  });
  it.each(['en', 'ar'] as const)('shows the words of a refusal (%s)', async (locale) => {
    const message = { en: "This plan can't be built in the demo.", ar: 'لا يمكن بناء هذه الخطة في العرض.' };
    answer(422, { ok: false, error: { code: 'PRACTICE-PLAN', message } });
    await mount(locale);
    expect(host.textContent).toContain(message[locale]);
    expect(host.textContent).not.toContain('PRACTICE');
    expect(host.querySelector('a')!.getAttribute('href')).toMatch(/^\/chat\/?$/);
    expect(await axeClean()).toEqual([]);
  });
  it('asks again on Try again after a network error', async () => {
    const f = vi.fn().mockRejectedValueOnce(new TypeError('offline')).mockResolvedValue(new Response(JSON.stringify(fixture)));
    vi.stubGlobal('fetch', f);
    await mount();
    expect(host.textContent).toContain(messages.en.practice.error.title);
    expect(await axeClean()).toEqual([]);
    await act(async () => host.querySelector('button')!.click());
    await act(async () => new Promise((r) => setTimeout(r, 0)));
    expect(f).toHaveBeenCalledTimes(2);
    expect(host.textContent).toContain(messages.en.practice.build.title);
  });
  it('sends a visitor whose session ended to the sign-in page', async () => {
    vi.stubGlobal('location', { ...window.location, replace });
    answer(401, { error: { code: 'signed_out' } });
    await mount();
    expect(replace).toHaveBeenCalledWith('/demo/');
  });
});

describe('the practice company', () => {
  beforeEach(() => void answer(200, fixture));

  it.each(['en', 'ar'] as const)('shows the build, the month and what waits (%s)', async (locale) => {
    await mount(locale);
    const m = messages[locale].practice;
    expect(headings()).toEqual([m.title, m.build.title, m.month.title, m.waiting.title]);
    const [build, month] = host.querySelectorAll('section');
    for (const key of ['build', 'teamCheck'] as const) expect(build!.textContent).toContain(fixture.notices[key][locale]);
    expect(month!.textContent).toContain(fixture.notices.month[locale]);
    expect([...build!.querySelectorAll('ol li')].map((li) => li.textContent)).toEqual(fixture.build.steps.map((s, i) => `${i + 1}${s.label[locale]}${s.count}`));
    expect(build!.textContent).toContain('86');
    // the count stands in the same box as the notice that says where the checks ran
    const box = [...build!.querySelectorAll('div')].find((d) => d.firstElementChild?.textContent === fixture.notices.build[locale])!;
    expect(box.textContent).toContain(m.build.checks.replace('{passed}', '110').replace('{total}', '110'));
    for (const n of ['91', '31', '15']) expect(build!.textContent).toContain(n);
    expect(build!.textContent).toContain(fixture.build.leftOut[0]![locale]);
    expect(month!.textContent).toContain(fixture.month.verdictLabel[locale]);
    expect(month!.textContent).toContain(fixture.month.notTested[1]![locale]);
    const rows = [...month!.querySelectorAll('tbody tr')];
    expect(rows).toHaveLength(6);
    for (const [i, row] of fixture.month.rows.entries()) {
      expect(rows[i]!.querySelector('th')!.textContent).toBe(row.label[locale]);
      expect(rows[i]!.querySelector('[data-status]')!.textContent).toBe(row.statusLabel[locale]); // the status is words
    }
    // amounts are the text sent, only grouped
    expect(rows[0]!.textContent).toContain('6,444.28');
    expect(rows[0]!.textContent).toContain(m.month.notYet);
    expect(rows[4]!.textContent).toContain('0.00');
    // the company sentence is said above the page by GroupNotice, so the page does not say it again
    expect(host.textContent).not.toContain(fixture.notices.company[locale]);
    expect(await axeClean()).toEqual([]);
  });
  it.each(['en', 'ar'] as const)('opens each number of the build to a list that is as long (%s)', async (locale) => {
    const names = { en: ['Head office', 'Branch 2'], ar: ['المقر الرئيسي', 'الفرع 2'] };
    const steps = [{ kind: 'location.branch', label: { en: 'Branches', ar: 'الفروع' }, count: 2, names }, ...fixture.build.steps.slice(1)];
    answer(200, { ...fixture, build: { ...fixture.build, steps } });
    await mount(locale);
    const [first, second] = host.querySelectorAll('section:first-of-type ol > li');
    expect(first!.querySelector('summary')!.textContent).toBe(`1${steps[0]!.label[locale]}2`);
    expect([...first!.querySelectorAll('details li')].map((li) => li.textContent)).toEqual(names[locale]);
    expect(second!.querySelector('details')).toBeNull(); // an answer from before the names has none
    expect(await axeClean()).toEqual([]);
  });
  describe('the parts switched on', () => {
    const names = { en: ['Customers', 'E-invoicing - ZATCA', 'Sales overview'], ar: ['العملاء', 'الفوترة الإلكترونية - هيئة الزكاة', 'نظرة عامة على المبيعات'] };
    const parts = { ...fixture.build.steps[1]!, count: 3, names };
    const read = (step: object) => void answer(200, { ...fixture, build: { ...fixture.build, steps: [step] } });
    it.each([
      ['en', '(sample)'],
      ['ar', '(تجريبي)'],
    ] as const)('marks each one that is only a sample, and no other (%s)', async (locale, mark) => {
      read({ ...parts, samples: [0, 1] });
      await mount(locale);
      const [customers, invoicing, overview] = names[locale];
      expect([...host.querySelectorAll('details li')].map((li) => li.textContent)).toEqual([`${customers} ${mark}`, `${invoicing} ${mark}`, overview]);
      expect([...host.querySelectorAll('details bdi')].map((b) => b.textContent)).toEqual(names[locale]); // the mark stands outside the name, in the direction of the page
      expect(await axeClean()).toEqual([]);
    });
    it('keeps the list shut when the answer does not say which are samples', async () => {
      read(parts);
      await mount('en');
      expect(host.querySelector('details')).toBeNull();
      expect(host.querySelector('ol > li')!.textContent).toBe('1Parts switched on3');
    });
    it.each([['a place that is not in the list', [3]], ['a word', ['0']], ['one mark', 0]] as const)('refuses samples given as %s', async (_name, samples) => {
      read({ ...parts, samples });
      expect((await readPractice()).kind).toBe('error');
    });
  });
  it.each(['en', 'ar'] as const)('leads from the invoices to what customers owe in the end (%s)', async (locale) => {
    const said = { en: 'customers owe 3,202.75: 9,604.68 less 6,401.93 of payments that wait', ar: 'يبقى على العملاء 3,202.75: 9,604.68 ناقص 6,401.93 من الدفعات المنتظرة' }[locale];
    const words = () => host.querySelectorAll('section')[1]!.textContent!.replace(/[\u200e\u200f]/g, '');
    await mount(locale);
    expect(words()).not.toContain(said);
    answer(200, { ...fixture, month: { ...fixture.month, owed: { sum: '9604.68', less: '6401.93', rest: '3202.75' } } });
    await mount(locale);
    expect(words()).toContain(said);
  });
  it('lists the orders the approval rules stopped first, with who approves in order', async () => {
    await mount();
    const rules = host.querySelector('ul[data-group="rules"]');
    const kept = host.querySelector('table[data-group="postings"]');
    expect(rules!.compareDocumentPosition(kept!)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    expect(rules!.querySelectorAll(':scope > li')).toHaveLength(3);
    expect(kept!.querySelectorAll('tbody tr')).toHaveLength(12);
    const po = rules!.querySelectorAll(':scope > li')[1]!;
    for (const words of ['PO-0001', '100,002.00', 'Al Mina Imports LLC', 'October 27, 2026', 'Large purchase order approval', 'General manager, then Owner']) expect(po.textContent).toContain(words);
  });
  it.each(['en', 'ar'] as const)('says the shared reason and approver once, over a compact table (%s)', async (locale) => {
    await mount(locale);
    const m = messages[locale].practice.waiting;
    const section = host.querySelector('section:last-of-type')!;
    const reason = fixture.held.find((h) => h.approvers.length === 0)!.reason[locale];
    expect(section.textContent!.split(reason)).toHaveLength(2);
    expect(section.textContent!.split(m.anyone)).toHaveLength(2);
    const table = section.querySelector('table')!;
    expect(table.getAttribute('role')).toBe('table');
    expect(table.querySelector('caption')!.textContent).toBe(m.postings);
    expect([...table.querySelectorAll('thead [role="columnheader"]')].map((c) => c.textContent)).toEqual([m.document, m.party, m.date, m.amount, m.decision]);
    const first = table.querySelector('tbody tr')!;
    expect(first.getAttribute('role')).toBe('row');
    expect(first.querySelector('th[scope="row"][role="rowheader"]')!.textContent).toBe(`${fixture.held[0]!.label[locale]} BILL-0001`);
    const cells = [...first.querySelectorAll('[role="cell"]')].map((c) => c.textContent);
    expect(cells).toHaveLength(4);
    expect(cells[0]).toBe(fixture.held[0]!.partyName[locale]);
    expect(cells[2]).toBe('AED 2,845.80');
    expect(await axeClean()).toEqual([]);
  });
  it('gives each entry its own reason when they differ', async () => {
    answer(200, changed((d) => void (d.held[1]!.reason = { en: 'Another reason.', ar: 'سبب آخر.' })));
    await mount();
    const m = messages.en.practice.waiting;
    const table = host.querySelector('table[data-group="postings"]')!;
    expect([...table.querySelectorAll('thead th')].map((c) => c.textContent)).toContain(m.reason);
    const rows = [...table.querySelectorAll('tbody tr')];
    expect(rows[1]!.textContent).toContain('Another reason.');
    for (const row of rows) expect(row.textContent).toContain(m.anyone);
    expect(host.querySelector('[data-shared]')).toBeNull();
    expect(await axeClean()).toEqual([]);
  });
  it('writes neither of the two technical words in its own text', () => {
    for (const locale of ['en', 'ar'] as const) {
      const values = JSON.stringify(messages[locale].practice, (_k, v: unknown) => v);
      expect(values.replace(/"postings":/g, '')).not.toMatch(/posting|posted|stand-?in|ترحيل|مرحّل|البديل/i);
    }
  });
  it.each(['en', 'ar'] as const)('says in one line that a company outside VAT has none, and hides no figure (%s)', async (locale) => {
    answer(200, { ...fixture, vatRegistered: false });
    await mount(locale);
    const m = messages[locale].practice.month;
    const month = () => host.querySelectorAll('section')[1]!;
    expect(month().querySelectorAll('tbody tr')).toHaveLength(4);
    expect(month().textContent).toContain(m.noVat);
    expect(month().textContent).not.toContain(fixture.month.rows[4]!.label[locale]);
    answer(200, { ...changed((d) => void (d.month.rows[4]!.expected = '0.01')), vatRegistered: false });
    await mount(locale);
    expect(month().querySelectorAll('tbody tr')).toHaveLength(5); // a figure that is not zero is shown, whatever the plan says
  });
  it.each(['en', 'ar'] as const)('says that its sales count invoices that still wait, which Home and Reports do not (%s)', async (locale) => {
    const line = (vat: string) => {
      const said = messages[locale].practice.month.drafts;
      return said.replace(/\{vat, select, yes \{(.*?)\} other \{(.*?)\}\}/, vat === 'yes' ? '$1' : '$2');
    };
    answer(200, fixture);
    await mount(locale);
    expect(host.textContent).toContain(line('yes'));
    answer(200, { ...fixture, vatRegistered: false });
    await mount(locale);
    expect(host.textContent).toContain(line('no'));
    for (const held of [fixture.held.filter((h) => !h.kind.endsWith('_invoice')), []]) { // only orders and payments, then nothing
      answer(200, { ...fixture, held });
      await mount(locale);
      expect(host.textContent).not.toContain(line('yes'));
    }
  });
  it('says so when nothing waits, and shows findings and a wording of the company sentence it does not know', async () => {
    answer(200, changed((d) => {
      d.held = [];
      d.notices.company = { en: 'Another sentence.', ar: 'جملة أخرى.' };
      (d.month as { warnings: unknown[] }).warnings = [{ severity: 'warning', label: { en: 'A figure moved.', ar: 'تغير رقم.' }, documents: [] }];
    }));
    await mount();
    for (const words of [messages.en.practice.waiting.empty, 'Another sentence.', 'A figure moved.']) expect(host.textContent).toContain(words);
  });
  it.each(['en', 'ar'] as const)('says the verdict in the words of the answer while items still wait (%s)', async (locale) => {
    // the page is read again after approvals: the released month with the plan's build
    answer(200, { ...fixture, month: released.month, held: fixture.held.filter((h) => released.held.some((r) => r.id === h.id)) });
    await mount(locale);
    const words = { en: 'Every figure matches. Some items still wait for a person.', ar: 'كل الأرقام مطابقة. وبعض العناصر ما زالت تنتظر قرار شخص.' };
    expect(released.month.verdict).toBe('pass');
    const verdict = host.querySelector('[data-verdict]')!;
    expect(verdict.querySelector('p')!.textContent).toBe(words[locale]);
    expect(verdict.querySelector('svg')!.getAttribute('data-icon')).toBe('statusWaiting');
    expect(host.querySelectorAll('ul[data-group="rules"] > li')).toHaveLength(3);
    expect(host.querySelector('table[data-group="postings"]')).toBeNull();
    answer(200, changed((d) => {
      d.month.verdict = 'pass';
      d.held = [];
    }));
    await mount(locale);
    expect(host.querySelector('[data-verdict] svg')!.getAttribute('data-icon')).toBe('statusDone');
  });
  it('shows names and labels as text, whatever they hold', async () => {
    const mark = '<img src=x onerror=alert(1)><b>n</b>';
    answer(200, changed((d) => {
      d.held[0]!.partyName = { en: mark, ar: mark };
      d.build.steps[0]!.label = { en: mark, ar: mark };
    }));
    await mount();
    expect(host.textContent!.split(mark)).toHaveLength(3);
    expect(host.querySelector('img, b')).toBeNull();
  });
  it('never claims a real build in its own words', () => {
    for (const locale of ['en', 'ar'] as const) {
      const own = JSON.stringify(messages[locale].practice);
      expect(own).not.toMatch(/real system|real build|went live|is live|your system is ready|النظام الحقيقي|البناء الحقيقي|جاهز للعمل/i);
      expect(own).not.toMatch(new RegExp(['fra', 'ppe|erp', 'next'].join(''), 'i'));
    }
  });
});

describe('the first visit', () => {
  beforeEach(() => {
    reduced = false;
    answer(200, fixture);
  });
  const open = async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
    await mount();
  };
  const pass = (ms: number) => act(async () => void vi.advanceTimersByTime(ms));

  it('shows the steps one after another, all within four seconds, and not again', async () => {
    await open();
    expect(waiting()).toBe(10); // eight steps, the totals and the checks
    await pass(400);
    expect(waiting()).toBe(9);
    await pass(3500);
    expect(waiting()).toBe(0);
    await mount();
    expect(waiting()).toBe(0);
  });
  it('can be skipped, and the focus stays in the section', async () => {
    await open();
    const find = () => [...host.querySelectorAll('button')].find((b) => b.textContent === messages.en.practice.build.skip);
    const skip = find()!;
    skip.focus();
    await act(async () => skip.click());
    expect(waiting()).toBe(0);
    expect(find()).toBeUndefined();
    expect(document.activeElement!.textContent).toBe(messages.en.practice.build.title);
  });
  it('shows the finished list after a reload in the middle', async () => {
    await open();
    await pass(400);
    await mount();
    expect(waiting()).toBe(0);
  });
  it('does not move anything with reduced motion', async () => {
    reduced = true;
    await open();
    expect(waiting()).toBe(0);
    expect(host.textContent).not.toContain(messages.en.practice.build.skip);
  });
});

describe('the switch', () => {
  it('has no such page in the product', () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    expect(() => PracticePage()).toThrow('not found');
  });
  it('has it in the judge demo', () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1');
    expect(PracticePage()).toBeTruthy();
  });
});

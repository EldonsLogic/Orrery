// @vitest-environment jsdom
// WEB-062: the payment reminder drafts of the online judge demo. The service is a fake; no request leaves the test. The fixture is real
// output of services/studio/practice/reminders.py (its test test_the_fixture_of_the_web_tests_is_real_output keeps it so).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import axe from 'axe-core';
import { messages, type Locale } from '../../i18n';
import { ReminderCard } from './ReminderCard';
import { readReminders } from './ReminderCardPort';
import fixture from './ReminderCard.fixture.json';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let host: HTMLElement;
const replace = vi.fn();
const writeText = vi.fn<(text: string) => Promise<void>>(async () => {});
const serve = (status: number, body: unknown) => {
  const f = vi.fn(async () => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal('fetch', f);
  return f;
};
const settle = () => act(async () => new Promise((r) => setTimeout(r, 0)));
async function mount(locale: Locale = 'en') {
  host = document.body.appendChild(document.createElement('main'));
  root = createRoot(host);
  await act(async () =>
    root!.render(
      <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
        <ReminderCard heading="h1" />
      </NextIntlClientProvider>,
    ),
  );
  await settle();
}
const button = (name: string) => [...host.querySelectorAll('button')].find((b) => b.textContent === name)!;
const press = async (name: string) => {
  await act(async () => button(name).click());
  await settle();
};
const letter = () => host.querySelector<HTMLElement>('[lang]')!;
const axeClean = async () =>
  (await axe.run(document.body, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] }, rules: { 'color-contrast': { enabled: false } } })).violations.map((v) => v.id);
const first = fixture.drafts.drafts[0]!;
const mine = first.lang as 'en' | 'ar';
const other = mine === 'ar' ? 'en' : 'ar';

beforeEach(() => {
  vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1');
  vi.stubGlobal('location', { ...window.location, replace });
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } });
});
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.innerHTML = '';
  replace.mockReset();
  writeText.mockReset();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe('the drafts', () => {
  it('shows each in the language of the customer, labelled as a draft that nothing sends', async () => {
    const f = serve(200, fixture.drafts);
    await mount();
    expect(f).toHaveBeenCalledWith('/v1/demo/reminders', expect.objectContaining({ credentials: 'same-origin', redirect: 'error' }));
    const drafts = host.querySelectorAll('li');
    expect(drafts).toHaveLength(fixture.drafts.drafts.length);
    for (const d of drafts) expect(d.textContent).toContain('Draft. Nothing is sent.');
    expect(letter().lang).toBe(mine);
    expect(letter().dir).toBe(mine === 'ar' ? 'rtl' : 'ltr');
    expect(letter().textContent).toBe(first.subject[mine] + first.text[mine]);
    expect([...host.querySelectorAll('button')].some((b) => /send/i.test(b.textContent!))).toBe(false);
    expect(host.querySelector('form')).toBeNull();
    expect(await axeClean()).toEqual([]);
  });

  it('copies the text that is on the page and says that nothing was sent', async () => {
    serve(200, fixture.drafts);
    await mount();
    await press('Copy the text');
    expect(writeText).toHaveBeenCalledWith(`${first.subject[mine]}\n\n${first.text[mine]}`);
    expect(host.querySelector('li [role="status"]')!.textContent).toBe('Copied. Nothing was sent.');
    await press(messages.en.practiceReminders.showIn[other]);
    expect(letter().lang).toBe(other);
    expect(host.querySelector('li [role="status"]')!.textContent).toBe('');
    await press('Copy the text');
    expect(writeText).toHaveBeenLastCalledWith(`${first.subject[other]}\n\n${first.text[other]}`);
  });

  it('says so when the browser does not let it copy', async () => {
    writeText.mockRejectedValueOnce(new Error('denied'));
    serve(200, fixture.drafts);
    await mount();
    await press('Copy the text');
    expect(host.querySelector('li [role="status"]')!.textContent).toBe(messages.en.practiceReminders.notCopied);
  });

  it('names a payment that waits, because the customer may have paid', async () => {
    const d = structuredClone(fixture.drafts);
    d.drafts[0]!.paymentsWaiting = [{ id: 'PAY-0001', amount: '10.00' }] as never;
    serve(200, d);
    await mount('ar');
    expect(host.querySelector('a[href$="?type=payment&id=PAY-0001"]')).not.toBeNull();
    expect(await axeClean()).toEqual([]);
  });
});

describe('no draft', () => {
  it.each(['en', 'ar'] as const)('says why in %s', async (locale) => {
    const said = messages[locale].practiceReminders;
    serve(200, fixture.none_entered);
    await mount(locale);
    expect(host.textContent).toContain(said.none_entered);
    act(() => root?.unmount());
    document.body.innerHTML = '';
    serve(200, fixture.none_late);
    await mount(locale);
    expect(host.textContent).toContain(said.none_late.split('{day}')[0]);
    expect(host.querySelector('a')!.textContent).toBe(fixture.none_late.empty!.next!.invoice);
    expect(host.querySelector('li')).toBeNull();
    expect(await axeClean()).toEqual([]);
  });

  it.each([
    [409, { error: { code: 'not_approved' } }, 'Approve your plan first.'],
    [409, { error: { code: 'PRACTICE-PLAN', message: { en: 'No currency.', ar: 'لا عملة.' } } }, 'No currency.'],
    [500, {}, 'The reminder drafts did not load'],
  ])('%i %j', async (status, body, words) => {
    serve(status, body);
    await mount();
    expect(host.textContent).toContain(words);
    expect(await axeClean()).toEqual([]);
  });

  it('loads again on request, and a session that ended goes to the sign-in of the demo', async () => {
    serve(500, {});
    await mount();
    serve(200, fixture.drafts);
    await press('Try again');
    expect(host.querySelectorAll('li').length).toBeGreaterThan(0);
    act(() => root?.unmount());
    serve(401, {});
    await mount();
    expect(replace).toHaveBeenCalledWith('/demo/');
  });
});

describe('what it does not draw', () => {
  const edit = (change: (d: Record<string, unknown>) => void, of: keyof typeof fixture = 'drafts') => {
    const d = structuredClone(fixture[of]) as Record<string, unknown>;
    change(d);
    return d;
  };
  it.each([
    ['drafts that do not say they are made up', edit((d) => delete d.standIn)],
    ['no draft without a reason', edit((d) => (d.empty = null), 'none_late')],
    ['drafts beside a reason for having none', edit((d) => (d.empty = structuredClone(fixture.none_late.empty)))],
    ['a due date that is no day', edit((d) => ((d.drafts as Array<Record<string, unknown>>)[0]!.dueDate = '31.10.2026'))],
    ['an amount that is no number', edit((d) => ((d.drafts as Array<Record<string, unknown>>)[0]!.amount = 'NaN'))],
  ])('%s', async (_name, body) => {
    serve(200, body);
    expect(await readReminders()).toEqual({ kind: 'error' });
  });
});

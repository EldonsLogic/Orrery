// @vitest-environment jsdom
// WEB-062: the payment reminder drafts of the online judge demo. The service is a fake; no request leaves the test. The fixture is real
// output of services/studio/practice/reminders.py (its test test_the_fixture_of_the_web_tests_is_real_output keeps it so).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import axe from 'axe-core';
import { messages, type Locale } from '../../i18n';
import { dayText } from '../../reports/format';
import { ReminderCard } from './ReminderCard';
import { ANSWER_MS } from './AskPort';
import { readReminders } from './ReminderCardPort';
import fixture from './ReminderCard.fixture.json';

// The waits for a busy service, when a test sets them; else the page's own.
const patient = vi.hoisted(() => ({ waits: null as number[] | null }));
vi.mock('../../demo/patient', async (original) => {
  const real = await original<typeof import('../../demo/patient')>();
  return {
    ...real,
    patientFetch: async (path: string, init: RequestInit) => {
      if (!patient.waits) return real.patientFetch(path, init);
      for (const ms of patient.waits) {
        await fetch(path, init);
        await new Promise<void>((done, stop) => {
          setTimeout(done, ms);
          init.signal!.addEventListener('abort', () => stop(init.signal!.reason as Error));
        });
      }
      return fetch(path, init);
    },
  };
});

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

  it.each(['en', 'ar'] as const)('says that every name and figure is made up, and each button names its invoice (%s)', async (locale) => {
    serve(200, fixture.drafts);
    await mount(locale);
    expect(host.textContent!.split(messages[locale].practiceReminders.madeUp)).toHaveLength(2);
    const names = [...host.querySelectorAll('li button')].map((b) => b.getAttribute('aria-label')!);
    expect(new Set(names).size).toBe(2 * fixture.drafts.drafts.length);
    for (const [i, b] of [...host.querySelectorAll('li button')].entries()) {
      expect(names[i]).toContain(b.textContent); // what is seen is part of what is heard
      expect(names[i]).toContain(fixture.drafts.drafts[Math.floor(i / 2)]!.invoice);
    }
    for (const lang of ['en', 'ar'] as const) expect(messages.en.practiceReminders.copyMark[lang]).toBe(messages.ar.practiceReminders.copyMark[lang]);
  });

  it('copies the text that is on the page and says that nothing was sent', async () => {
    serve(200, fixture.drafts);
    await mount();
    await press('Copy the text');
    expect(writeText).toHaveBeenCalledWith(`${messages[mine].practiceReminders.copyMark[mine]}\n\n${first.subject[mine]}\n\n${first.text[mine]}`);
    expect(host.querySelector('li [role="status"]')!.textContent).toBe('Copied. Nothing was sent.');
    await press(messages.en.practiceReminders.showIn[other]);
    expect(letter().lang).toBe(other);
    expect(host.querySelector('li [role="status"]')!.textContent).toBe('');
    await press('Copy the text');
    expect(writeText).toHaveBeenLastCalledWith(`${messages[other].practiceReminders.copyMark[other]}\n\n${first.subject[other]}\n\n${first.text[other]}`);
  });

  it.each(['drafts', 'look_ahead'] as const)('every draft says that it is one, on the page and in what is copied (%s)', async (kind) => {
    const data = fixture[kind];
    serve(200, kind === 'drafts' ? data : fixture.none_late);
    await mount();
    if (kind === 'look_ahead') {
      serve(200, data);
      await press(messages.en.practiceReminders.seeAhead.replace('{day}', dayText(fixture.none_late.ahead, 'en')));
    }
    const drafts = [...host.querySelectorAll('li')];
    expect(drafts).toHaveLength(data.drafts.length);
    for (const li of drafts) {
      for (let turn = 0; turn < 2; turn++) {
        expect(li.textContent).toContain(data.label.en);
        const lang = li.querySelector<HTMLElement>('[lang]')!.lang as 'en' | 'ar';
        const [copy, turnOver] = [...li.querySelectorAll('button')];
        await act(async () => copy!.click());
        expect(writeText.mock.lastCall![0].startsWith(`${messages.en.practiceReminders.copyMark[lang]}\n\n`)).toBe(true);
        await act(async () => turnOver!.click());
      }
    }
    expect(writeText).toHaveBeenCalledTimes(2 * drafts.length);
  });

  it.each(['en', 'ar'] as const)('names the day the drafts are of (%s)', async (locale) => {
    serve(200, fixture.drafts);
    await mount(locale);
    expect(host.textContent).toContain(messages[locale].practiceReminders.lateAt.replace('{day}', dayText(fixture.drafts.asOf, locale)));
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
    [409, { error: { code: 'not_approved' } }, 'Approve your plan first, or finish the open question in the chat.'],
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

describe('a service that cannot answer now', () => {
  const later = () => {
    let open: (r: Response) => void = () => {};
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>((r) => (open = r))));
    return (status: number, body: unknown) => act(async () => open(new Response(JSON.stringify(body), { status })));
  };

  it('keeps the button of a second try in reach, and moves the reading place to the page when it goes away', async () => {
    serve(500, {});
    await mount();
    const again = button('Try again');
    again.focus();
    let answer = later();
    await act(async () => again.click());
    expect([again.isConnected, again.disabled, again.getAttribute('aria-busy'), document.activeElement === again]).toEqual([true, false, 'true', true]);
    expect([...host.querySelectorAll('[role="status"]')].map((e) => e.textContent)).toContain(messages.en.practiceReminders.loading);
    await act(async () => again.click()); // a second press while it runs asks nothing more
    expect(fetch).toHaveBeenCalledTimes(1);
    await answer(500, {});
    await settle();
    expect([again.getAttribute('aria-busy'), document.activeElement === again]).toEqual([null, true]);
    answer = later();
    await act(async () => again.click());
    await answer(200, fixture.drafts);
    await settle();
    expect(host.querySelectorAll('li').length).toBeGreaterThan(0);
    expect(document.activeElement).toBe(host.querySelector('h1'));
  });

  it('leaves the reading place where the visitor put it meanwhile', async () => {
    serve(500, {});
    await mount();
    const elsewhere = document.body.appendChild(document.createElement('button'));
    const answer = later();
    await press('Try again');
    elsewhere.focus();
    await answer(200, fixture.drafts);
    await settle();
    expect(host.querySelectorAll('li').length).toBeGreaterThan(0);
    expect(document.activeElement).toBe(elsewhere);
  });

  it('does not lead anybody to the sign-in who has left the page', async () => {
    serve(500, {});
    await mount();
    const answer = later();
    await press('Try again');
    act(() => root?.unmount());
    root = null;
    await answer(401, {});
    await settle();
    expect(replace).not.toHaveBeenCalled();
  });

  it.each(['en', 'ar'] as const)('says that a service is busy, also when it was asked for half a minute and answers slowly (%s)', async (locale) => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    patient.waits = [2000, 3000, 5000, 8000, 12_000].map((gap) => gap + 1000); // the longest a page asks by itself, and a second for each answer
    try {
      const f = serve(429, { error: { code: 'busy' } });
      host = document.body.appendChild(document.createElement('main'));
      root = createRoot(host);
      await act(async () =>
        root!.render(
          <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
            <ReminderCard heading="h1" />
          </NextIntlClientProvider>,
        ),
      );
      await act(async () => vi.advanceTimersByTimeAsync(ANSWER_MS));
      expect(f).toHaveBeenCalledTimes(6); // the last try goes out too
      expect(host.textContent).toContain(messages[locale].practiceReminders.busy);
      expect(host.textContent).not.toContain(messages[locale].practiceReminders.errorText);
    } finally {
      patient.waits = null;
      vi.useRealTimers();
    }
  });

  it('waits no longer than its limit for the drafts of a later day, says so, and the button works again', async () => {
    serve(200, fixture.none_late);
    await mount();
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    try {
      vi.stubGlobal('fetch', vi.fn((_path: string, init: RequestInit) => new Promise((_ok, no) => init.signal!.addEventListener('abort', () => no(init.signal!.reason as Error)))));
      const see = button(messages.en.practiceReminders.seeAhead.replace('{day}', dayText(fixture.none_late.ahead, 'en')));
      await act(async () => see.click());
      await act(async () => vi.advanceTimersByTimeAsync(ANSWER_MS));
      expect(host.textContent).toContain(messages.en.practiceReminders.errorText);
      expect(see.getAttribute('aria-busy')).toBeNull();
      serve(200, fixture.look_ahead);
      await act(async () => see.click());
      await act(async () => vi.advanceTimersByTimeAsync(0));
      expect(host.querySelectorAll('li')).toHaveLength(fixture.look_ahead.drafts.length);
    } finally {
      vi.useRealTimers();
    }
  });

  const CASES = [['en', 'busy', 'rate'], ['ar', 'busy', 'rate'], ['en', 'dailyLimit', 'daily_limit'], ['ar', 'dailyLimit', 'daily_limit']] as const;

  it.each(CASES)('has its own sentence, in %s (%s)', async (locale, key, code) => {
    serve(429, { error: { code } });
    await mount(locale);
    const said = messages[locale].practiceReminders;
    expect(host.textContent).toContain(said[key]);
    expect(host.textContent).not.toContain(said.errorText);
    expect(button(said.retry) === undefined).toBe(key === 'dailyLimit');
  });

  it.each(CASES)('has its own sentence for a look ahead too, in %s (%s)', async (locale, key, code) => {
    serve(200, fixture.none_late);
    await mount(locale);
    serve(429, { error: { code } });
    const said = messages[locale].practiceReminders;
    await press(said.seeAhead.replace('{day}', dayText(fixture.none_late.ahead, locale)));
    expect(host.textContent).toContain(said[key]);
    expect(host.textContent).not.toContain(said.errorText);
  });
});

describe('looking ahead', () => {
  const none = fixture.none_late;
  const ahead = fixture.look_ahead;
  const end = (locale: Locale) => dayText(none.asOf, locale);
  const later = (locale: Locale) => dayText(none.ahead, locale);
  const words = (locale: Locale, key: 'seeAhead' | 'lookingAhead' | 'backTo' | 'nowAhead' | 'nowBack', day: string) =>
    messages[locale].practiceReminders[key].replace('{day}', day);
  const announced = () => host.querySelector('section > [role="status"]')!.textContent;

  it.each(['en', 'ar'] as const)('shows the drafts of the named day and comes back, in %s', async (locale) => {
    const f = serve(200, none);
    await mount(locale);
    expect(host.textContent).toContain(messages[locale].practiceReminders.none_late.split('{day}')[0]);
    expect(announced()).toBe('');
    serve(200, ahead);
    const asked = vi.mocked(fetch);
    await press(words(locale, 'seeAhead', later(locale)));
    expect(asked).toHaveBeenCalledWith(`/v1/demo/reminders?on=${none.ahead}`, expect.objectContaining({ credentials: 'same-origin' }));
    expect(asked.mock.calls[0]![1]!.method).toBeUndefined(); // it only reads
    expect(f).toHaveBeenCalledTimes(1);
    expect(host.querySelectorAll('li')).toHaveLength(ahead.drafts.length);
    const line = words(locale, 'lookingAhead', later(locale));
    if (locale === 'en') expect(line).toContain('if nobody pays by then');
    for (const d of host.querySelectorAll('li')) expect(d.textContent).toContain(line); // one of them may be read alone
    expect(document.activeElement!.textContent).toBe(line);
    expect(host.textContent!.indexOf(line)).toBeLessThan(host.textContent!.indexOf(ahead.drafts[0]!.invoice));
    expect(announced()).toBe(words(locale, 'nowAhead', later(locale)));
    expect(host.textContent).not.toContain(messages[locale].practiceReminders.none_late.split('{day}')[0]);
    expect(await axeClean()).toEqual([]);

    await press(words(locale, 'backTo', end(locale)));
    expect(asked).toHaveBeenCalledTimes(1); // the month's end is still here
    expect(host.querySelector('li')).toBeNull();
    expect(document.activeElement).toBe(button(words(locale, 'seeAhead', later(locale))));
    expect(announced()).toBe(words(locale, 'nowBack', end(locale)));
  });

  it('offers no day when the service names none', async () => {
    serve(200, { ...none, ahead: undefined }); // JSON leaves it out
    await mount();
    expect(host.querySelector('button')).toBeNull();
    act(() => root?.unmount());
    document.body.innerHTML = '';
    serve(200, fixture.none_entered);
    await mount();
    expect(host.querySelector('button')).toBeNull();
  });

  it.each([
    [409, { error: { code: 'PRACTICE-DATE', message: { en: 'That day cannot be shown.', ar: 'لا يمكن.' } } }, 'That day cannot be shown.'],
    [500, {}, messages.en.practiceReminders.errorText],
    [200, fixture.none_late, messages.en.practiceReminders.errorText], // a route that lost the day is not drawn as a look ahead
  ])('stays at the month end and says why on %i %j', async (status, body, said) => {
    serve(200, none);
    await mount();
    serve(status, body);
    await press(words('en', 'seeAhead', later('en')));
    expect(host.querySelector('[role="alert"]')!.textContent).toContain(said);
    expect(host.querySelector('li')).toBeNull();
    expect(host.textContent).toContain(messages.en.practiceReminders.none_late.split('{day}')[0]);
    expect(await axeClean()).toEqual([]);
    serve(200, ahead);
    await press(words('en', 'seeAhead', later('en')));
    expect(host.querySelectorAll('li')).toHaveLength(ahead.drafts.length);
    expect(host.querySelector('[role="alert"]')).toBeNull();
  });

  it('reads the month end again when the day has no draft any more', async () => {
    serve(200, none);
    await mount();
    const emptied = { ...ahead, drafts: [], empty: fixture.none_entered.empty };
    vi.stubGlobal('fetch', vi.fn(async (path: string) => new Response(JSON.stringify(path.includes('?on=') ? emptied : fixture.none_entered))));
    await press(words('en', 'seeAhead', later('en')));
    await settle();
    expect(host.textContent).toContain(messages.en.practiceReminders.none_entered);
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
    ['a look ahead nobody asked for', edit(() => {}, 'look_ahead')],
    ['a day to look ahead to that is not after the month', edit((d) => (d.ahead = d.asOf), 'none_late')],
    ['a day to look ahead to beside drafts', edit((d) => (d.ahead = '2026-11-30'))],
  ])('%s', async (_name, body) => {
    serve(200, body);
    expect(await readReminders()).toEqual({ kind: 'error' });
  });
});

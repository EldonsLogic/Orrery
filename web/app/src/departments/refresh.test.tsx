// @vitest-environment jsdom
// WEB-025: a department home reads again on demand (ADR-0126 item 11), the same way the reports screen does.
import { afterEach, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../i18n';
import { DepartmentsMessages, DepartmentsView } from '../components/departments/DepartmentsView';
import { fakePort } from './fixture';
import { departmentMessages } from './messages';
import type { HomeAnswer } from './types';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let host: HTMLElement | null = null;
afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  root = null;
  vi.useRealTimers();
});

type Port = ReturnType<typeof fakePort>;

async function mount(port: Port, locale: 'en' | 'ar' = 'en') {
  host = document.createElement('div');
  host.dir = locale === 'ar' ? 'rtl' : 'ltr';
  document.body.append(host);
  root = createRoot(host);
  await act(async () =>
    root!.render(
      <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
        <DepartmentsMessages><DepartmentsView port={port} department="sales" /></DepartmentsMessages>
      </NextIntlClientProvider>,
    ),
  );
  await act(async () => {});
  const button = [...host.querySelectorAll('button')].find((b) => b.textContent === departmentMessages[locale].controls.refresh)!;
  return { button, host };
}

/** A port whose home reads wait until the test resolves them by hand. */
function slowPort() {
  const port = fakePort(['owner']);
  const real = port.home.bind(port);
  const pending: Array<(answer?: HomeAnswer) => Promise<void>> = [];
  let hold = false;
  port.home = (id) => {
    if (!hold) return real(id);
    return new Promise<HomeAnswer>((resolve) => {
      pending.push(async (answer) => resolve(answer ?? (await real(id))));
    });
  };
  return { port, pending, slow: () => { hold = true; } };
}

const announced = (h: HTMLElement, locale: 'en' | 'ar' = 'en') =>
  [...h.querySelectorAll('[role="status"]')].find((n) => n.textContent === departmentMessages[locale].state.refreshed);

const tab = (h: HTMLElement, name: string) => [...h.querySelectorAll('nav a')].find((a) => a.textContent === name) as HTMLAnchorElement;

for (const locale of ['en', 'ar'] as const) {
  it(`${locale}: a Refresh button reads the open home again and announces busy, then done`, async () => {
    const { port, pending, slow } = slowPort();
    const home = vi.spyOn(port, 'home');
    const { button, host: h } = await mount(port, locale);
    expect(button.type).toBe('button');
    expect(announced(h, locale)).toBeUndefined(); // a first load is not announced as refreshed
    slow();
    await act(async () => button.click());
    expect(home.mock.calls).toEqual([['sales'], ['sales']]);
    const busy = [...h.querySelectorAll('[role="status"]')].find((n) => n.textContent?.includes(departmentMessages[locale].state.loading));
    expect(busy!.closest('[aria-live="polite"]')).toBeTruthy();
    await act(async () => { await pending[0]!(); });
    expect(announced(h, locale)!.closest('[aria-live="polite"]')).toBeTruthy();
    // A second refresh takes the message away while it reads, so it is announced again.
    await act(async () => button.click());
    expect(announced(h, locale)).toBeUndefined();
    await act(async () => { await pending[1]!(); });
    expect(announced(h, locale)).toBeTruthy();
  });
}

it('keeps keyboard focus, is never natively disabled and ignores a second click while reading', async () => {
  const { port, pending, slow } = slowPort();
  const { button } = await mount(port);
  slow();
  button.focus();
  await act(async () => button.click());
  await act(async () => button.click());
  expect(pending.length).toBe(1);
  expect(button.disabled).toBe(false);
  expect(button.getAttribute('aria-disabled')).toBe('true');
  expect(document.activeElement).toBe(button);
  await act(async () => { await pending[0]!(); });
  expect(button.getAttribute('aria-disabled')).toBe('false');
  expect(document.activeElement).toBe(button);
});

it('ignores a late answer for another department and does not call its first load refreshed', async () => {
  const { port, pending, slow } = slowPort();
  const { button, host: h } = await mount(port);
  h.addEventListener('click', (e) => e.preventDefault()); // jsdom cannot follow the tab link
  slow();
  await act(async () => button.click()); // sales, still reading
  await act(async () => tab(h, departmentMessages.en.names.purchasing).click());
  expect(pending.length).toBe(2);
  await act(async () => { await pending[1]!(); });
  const purchasing = h.textContent;
  expect(announced(h)).toBeUndefined();
  await act(async () => { await pending[0]!(); }); // the sales answer arrives last
  expect(h.textContent).toBe(purchasing);
});

it('waits out a rate limit before it reads again', async () => {
  const { port, pending, slow } = slowPort();
  const { button, host: h } = await mount(port);
  slow();
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] });
  await act(async () => button.click());
  await act(async () => { await pending[0]!({ ok: false, code: 'rate_limited', retryAfter: 5 }); });
  expect(h.textContent).toContain(departmentMessages.en.errors.rate_limited);
  expect(announced(h)).toBeUndefined();
  expect(button.getAttribute('aria-disabled')).toBe('true');
  await act(async () => button.click());
  expect(pending.length).toBe(1);
  await act(async () => { vi.advanceTimersByTime(5000); });
  expect(button.getAttribute('aria-disabled')).toBe('false');
  await act(async () => button.click());
  expect(pending.length).toBe(2);
});

it('a read that starts for another reason during a refresh is a first load, not a refresh', async () => {
  const { port, pending, slow } = slowPort();
  const { button, host: h } = await mount(port);
  slow();
  await act(async () => button.click());
  const next = slowPort();
  await act(async () =>
    root!.render(
      <NextIntlClientProvider locale="en" messages={messages.en} timeZone="UTC">
        <DepartmentsMessages><DepartmentsView port={next.port} department="sales" /></DepartmentsMessages>
      </NextIntlClientProvider>,
    ),
  );
  await act(async () => {});
  expect(pending.length).toBe(1);
  expect(h.textContent).not.toContain(departmentMessages.en.state.loading);
  expect(announced(h)).toBeUndefined();
});

/**
 * Presses Refresh as soon as the rate-limit answer is in the page: after React's commit and before the effects it left
 * for after paint. act() would flush those first, so this runs outside it.
 */
async function pressAtFirstFrame(h: HTMLElement, button: HTMLButtonElement, answer: () => void) {
  const env = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean };
  env.IS_REACT_ACT_ENVIRONMENT = false;
  try {
    await new Promise<void>((done) => {
      const seen = new MutationObserver(() => {
        if (!h.textContent!.includes(departmentMessages.en.errors.rate_limited)) return;
        seen.disconnect();
        button.click();
        done();
      });
      seen.observe(h, { childList: true, subtree: true, characterData: true });
      answer();
    });
    await new Promise((r) => setTimeout(r, 20));
  } finally {
    env.IS_REACT_ACT_ENVIRONMENT = true;
  }
}

it('a press in the first frame of a rate limit reads nothing', async () => {
  const { port, pending, slow } = slowPort();
  const { button, host: h } = await mount(port);
  slow();
  await act(async () => button.click());
  await pressAtFirstFrame(h, button, () => void pending[0]!({ ok: false, code: 'rate_limited', retryAfter: 5 }));
  expect(pending.length).toBe(1);
  expect(button.getAttribute('aria-disabled')).toBe('true');
});

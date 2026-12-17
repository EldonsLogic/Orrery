// @vitest-environment jsdom
// WEB-006: the report screen reads again on demand (contract report-routes.md section 6: no stream surface yet).
import { afterEach, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../i18n';
import { ReportsMessages, ReportsView } from '../components/reports/ReportsView';
import { fakePort } from './fixture';
import type { ReportParams, RunAnswer } from './types';
import { reportMessages } from './messages';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let host: HTMLElement | null = null;
afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  root = null;
});

for (const locale of ['en', 'ar'] as const) {
  it(`${locale}: a Refresh button runs the open report again and keeps the choice`, async () => {
    const port = fakePort(['owner']);
    const run = vi.spyOn(port, 'run');
    host = document.createElement('div');
    document.body.append(host);
    root = createRoot(host);
    await act(async () =>
      root!.render(
        <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
          <ReportsMessages><ReportsView port={port} /></ReportsMessages>
        </NextIntlClientProvider>,
      ),
    );
    await act(async () => {});
    const first = run.mock.calls.length;
    expect(first).toBe(1);
    const button = [...host.querySelectorAll('button')].find((b) => b.textContent === reportMessages[locale].controls.refresh)!;
    expect(button).toBeTruthy();
    await act(async () => button.click());
    await act(async () => {});
    expect(run.mock.calls.length).toBe(2);
    expect(run.mock.calls[1]).toEqual(run.mock.calls[0]);
  });
}

async function mount(port: ReturnType<typeof fakePort>, locale: 'en' | 'ar' = 'en') {
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  await act(async () =>
    root!.render(
      <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
        <ReportsMessages><ReportsView port={port} /></ReportsMessages>
      </NextIntlClientProvider>,
    ),
  );
  await act(async () => {});
  const button = [...host.querySelectorAll('button')].find((b) => b.textContent === reportMessages[locale].controls.refresh)!;
  return { button, host };
}

/** A port whose runs wait until the test resolves them by hand. */
function slowPort() {
  const port = fakePort(['owner']);
  const real = port.run.bind(port);
  const pending: Array<{ params: ReportParams; done: () => Promise<void> }> = [];
  let hold = false;
  port.run = (id, params) => {
    if (!hold) return real(id, params);
    return new Promise<RunAnswer>((resolve) => {
      pending.push({ params, done: async () => resolve(await real(id, params)) });
    });
  };
  return { port, pending, slow: () => { hold = true; } };
}

it('the button keeps keyboard focus and is not natively disabled while a refresh runs', async () => {
  const { port, pending, slow } = slowPort();
  const { button } = await mount(port);
  slow();
  button.focus();
  await act(async () => button.click());
  expect(button.disabled).toBe(false);
  expect(button.getAttribute('aria-disabled')).toBe('true');
  expect(document.activeElement).toBe(button);
  await act(async () => { await pending[0]!.done(); });
  expect(document.activeElement).toBe(button);
  expect(button.getAttribute('aria-disabled')).toBe('false');
});

it('a second click while a run is in flight is ignored', async () => {
  const { port, pending, slow } = slowPort();
  const run = vi.spyOn(port, 'run');
  const { button } = await mount(port);
  const before = run.mock.calls.length;
  slow();
  await act(async () => button.click());
  await act(async () => button.click());
  expect(run.mock.calls.length).toBe(before + 1);
  expect(pending.length).toBe(1);
});

it('an answer for an earlier choice does not replace a newer one', async () => {
  const { port, pending, slow } = slowPort();
  const { button, host: h } = await mount(port);
  slow();
  await act(async () => button.click()); // run A: period 1
  const select = h.querySelector('select')!;
  const other = [...select.options].find((o) => o.value !== select.value)!.value;
  await act(async () => {
    const set = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')!.set!;
    set.call(select, other);
    select.dispatchEvent(new Event('change', { bubbles: true }));
  }); // run B: period 2
  expect(pending.length).toBe(2);
  await act(async () => { await pending[1]!.done(); });
  const newer = h.textContent;
  await act(async () => { await pending[0]!.done(); }); // the older answer arrives last
  expect(h.textContent).toBe(newer);
  expect(h.textContent).not.toContain(reportMessages.en.state.loading);
});

for (const locale of ['en', 'ar'] as const) {
  it(`${locale}: a finished refresh is announced politely, a first load is not`, async () => {
    const port = fakePort(['owner']);
    const { button, host: h } = await mount(port, locale);
    const text = reportMessages[locale].state.refreshed;
    expect(h.querySelector('[role="status"]')?.textContent ?? '').not.toContain(text);
    await act(async () => button.click());
    await act(async () => {});
    const live = [...h.querySelectorAll('[role="status"]')].find((n) => n.textContent === text);
    expect(live).toBeTruthy();
    expect(live!.closest('[aria-live="polite"]')).toBeTruthy();
  });
}

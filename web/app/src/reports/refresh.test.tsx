// @vitest-environment jsdom
// WEB-006: the report screen reads again on demand (contract report-routes.md section 6: no stream surface yet).
import { afterEach, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../i18n';
import { ReportsMessages, ReportsView } from '../components/reports/ReportsView';
import { fakePort } from './fixture';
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

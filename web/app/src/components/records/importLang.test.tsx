// @vitest-environment jsdom
// QA-014 A-11: text from the user's own file carries its language in the mapping and preview steps.
import { afterEach, describe, expect, it } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../../i18n';
import { fixtureData as D } from '../../records/fixture/rows';
import { ImportWizard } from './ImportWizard';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let host: HTMLElement | null = null;
afterEach(() => { act(() => root?.unmount()); host?.remove(); root = null; host = null; });

describe('import wizard', () => {
  it('sets lang on file headers and previewed values', async () => {
    host = document.createElement('div');
    document.body.append(host);
    root = createRoot(host);
    act(() => root!.render(
      <NextIntlClientProvider locale="en" messages={messages.en} timeZone="UTC">
        <ImportWizard data={D} entityId="customer" caller={{ roleIds: ['owner'] }} />
      </NextIntlClientProvider>,
    ));
    const fields = D.entities.find((e) => e.id === 'customer')!.fields;
    const csv = `${fields.map((f) => f.labels.en).join(',')}\n${fields.map(() => 'شركة النور').join(',')}\n`;
    const input = host.querySelector<HTMLInputElement>('input[type="file"]')!;
    Object.defineProperty(input, 'files', { value: [{ name: 'a.csv', type: 'text/csv', size: csv.length, text: async () => csv }] });
    await act(async () => { input.dispatchEvent(new Event('change', { bubbles: true })); });

    expect(host.querySelector('bdi[lang="en"]')?.textContent).toBe(fields[0]!.labels.en);
    const next = [...host.querySelectorAll('button')].find((b) => b.textContent === messages.en.records.import.next)!;
    expect(next.disabled).toBe(false);
    act(() => next.click());
    expect(host.querySelector('td bdi[lang="ar"]')?.textContent).toBe('شركة النور');
  });
});

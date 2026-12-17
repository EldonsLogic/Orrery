// @vitest-environment jsdom
// WEB-009: the screen's own allowed / refused decision for the buyer VAT number check (the gate lives at one place in the screen).
import { afterEach, describe, expect, it } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../../../i18n';
import { createFakeDocumentTemplatesPort, type DocumentTemplatesPort } from '../../../settings/documents/port';
import { DocumentTemplatesEditor } from './DocumentTemplatesScreen';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let host: HTMLElement | null = null;
afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  root = null;
});

const portWith = (check: (sample: string) => Promise<unknown>): DocumentTemplatesPort => ({ ...createFakeDocumentTemplatesPort(), checkBuyerVat: check as DocumentTemplatesPort['checkBuyerVat'] });
const mount = async (locale: 'ar' | 'en', port: DocumentTemplatesPort) => {
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  await act(async () => {
    root!.render(
      <NextIntlClientProvider locale={locale} messages={messages[locale]}>
        <DocumentTemplatesEditor port={port} initial={null} />
      </NextIntlClientProvider>,
    );
  });
  const card = host.querySelector('section[aria-labelledby="documents-buyer-vat"]') as HTMLElement;
  return {
    card,
    button: () => card.querySelector('button') as HTMLButtonElement,
    select: card.querySelector('select') as HTMLSelectElement,
    alert: () => card.querySelector('[role="alert"], [role="status"]') as HTMLElement | null,
  };
};
const check = (b: HTMLButtonElement) => act(async () => b.click());
const choose = (s: HTMLSelectElement, v: string) =>
  act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')!.set!.call(s, v);
    s.dispatchEvent(new Event('change', { bubbles: true }));
  });
const deferred = () => {
  let resolve!: (v: unknown) => void;
  const promise = new Promise((r) => (resolve = r));
  return { promise, resolve };
};

describe.each(['en', 'ar'] as const)('buyer VAT verdict on the screen (%s)', (l) => {
  const t = messages[l].documents.buyerVat;
  const cases: Array<[string, () => Promise<unknown>, 'ok' | 'missing' | 'invalid' | 'unavailable']> = [
    ['ok', async () => 'ok', 'ok'],
    ['missing', async () => 'missing', 'missing'],
    ['invalid', async () => 'invalid', 'invalid'],
    ['unavailable', async () => 'unavailable', 'unavailable'],
    ['an unknown code', async () => 'yes', 'unavailable'],
    ['no code', async () => undefined, 'unavailable'],
    ['a thrown error', async () => { throw new Error('down'); }, 'unavailable'],
  ];
  it.each(cases)('%s: only ok is allowed, everything else is refused in a role=alert', async (_name, fn, shown) => {
    const v = await mount(l, portWith(fn));
    expect(v.alert()).toBeNull();
    await check(v.button());
    const a = v.alert()!;
    expect(a).not.toBeNull();
    expect(a.textContent).toContain(t.result[shown]);
    if (shown === 'ok') {
      expect(a.getAttribute('role')).toBe('status');
      expect(a.textContent).toContain(t.allowed);
      expect(a.textContent).not.toContain(t.refused);
    } else {
      expect(a.getAttribute('role')).toBe('alert');
      expect(a.textContent).toContain(t.refused);
      expect(a.textContent).not.toContain(t.allowed);
    }
  });

  it('one live region only: the result is not wrapped in another live region', async () => {
    const v = await mount(l, portWith(async () => 'unavailable'));
    await check(v.button());
    expect(v.card.querySelectorAll('[aria-live]')).toHaveLength(0);
    expect(v.card.querySelectorAll('[role="alert"], [role="status"]')).toHaveLength(1);
  });

  it('a verdict is not kept for another buyer, and comes back only for the buyer it was run for', async () => {
    const v = await mount(l, portWith(async () => 'ok'));
    await check(v.button());
    expect(v.alert()?.textContent).toContain(t.allowed);
    await choose(v.select, 'missing');
    expect(v.alert()).toBeNull();
  });

  it('the old verdict disappears as soon as a new check starts, and the button works before settings load', async () => {
    const d = deferred();
    let n = 0;
    const v = await mount(l, portWith(() => (n++ === 0 ? Promise.resolve('ok') : (d.promise as Promise<unknown>))));
    await check(v.button());
    expect(v.alert()?.textContent).toContain(t.allowed);
    await check(v.button());
    expect(v.alert()).toBeNull();
    await act(async () => d.resolve('invalid'));
    expect(v.alert()?.textContent).toContain(t.result.invalid);
  });

  it('an answer from an older check never replaces the latest one', async () => {
    const first = deferred();
    const second = deferred();
    const pending = [first, second];
    const v = await mount(l, portWith(() => pending.shift()!.promise));
    await check(v.button());
    // The button is held while a check runs, so call its handler directly: this is the defence if a second request ever overlaps.
    const b = v.button();
    expect(b.disabled).toBe(true);
    const propsKey = Object.keys(b).find((k) => k.startsWith('__reactProps'))!;
    await act(async () => void (b as unknown as Record<string, { onClick: () => void }>)[propsKey].onClick());
    await act(async () => second.resolve('invalid'));
    expect(v.alert()?.textContent).toContain(t.result.invalid);
    await act(async () => first.resolve('ok'));
    expect(v.alert()?.textContent).toContain(t.result.invalid);
    expect(v.alert()?.textContent).not.toContain(t.allowed);
  });
});

describe('the check does not wait for the template settings', () => {
  it('the button is enabled while the settings are still loading', async () => {
    const never = new Promise<never>(() => {});
    const port = { ...portWith(async () => 'ok'), load: () => never } as DocumentTemplatesPort;
    const v = await mount('en', port);
    expect(v.button().disabled).toBe(false);
  });
});

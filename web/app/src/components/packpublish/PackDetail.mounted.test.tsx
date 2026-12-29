// @vitest-environment jsdom
// WEB-050 round 3: drive the real confirm button in the mounted detail, in both locales (the helper tests alone would not catch a wiring regression).
import { afterEach, describe, expect, it } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages, type Locale } from '../../i18n';
import { fixtureDrafts } from '../../packpublish/fixture';
import type { PackPublishPort } from '../../packpublish/port';
import type { Me } from '../../packpublish/types';
import { PackDetail } from './PackDetail';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let host: HTMLElement | null = null;
afterEach(() => { act(() => root?.unmount()); host?.remove(); root = null; host = null; });

const signer: Me = { staffId: 'staff-sample-fnd-2' };
const ready = fixtureDrafts.find((x) => x.id === 'PD-sample-ae-190')!;

function mount(port: PackPublishPort, locale: Locale, onDone: () => void) {
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  act(() => root!.render(
    <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
      <PackDetail draft={ready} me={signer} port={port} locale={locale} onDone={onDone} />
    </NextIntlClientProvider>,
  ));
}
const btn = (label: string) => [...host!.querySelectorAll('button')].find((b) => b.textContent?.trim() === label) as HTMLButtonElement;
const click = (el: Element) => act(async () => { (el as HTMLElement).click(); });
const port = (publish: PackPublishPort['publish']): PackPublishPort => ({ list: async () => ({ ok: false, code: 'x' }), signOff: async () => ({ ok: true }), publish });

describe.each(['en', 'ar'] as const)('mounted confirm button (%s)', (l) => {
  const m = messages[l].console.packs;
  const errors = m.errors as Record<string, string>;
  it('shows the localized sentence for a refusal, never the code, and does not reload', async () => {
    let done = 0;
    mount(port(async () => ({ ok: false, code: 'PP-012' })), l, () => { done += 1; });
    await click(btn(m.publish));
    await click(btn(m.publishConfirm.confirm));
    const text = host!.textContent ?? '';
    expect(text).toContain(m.refusedTitle);
    expect(text).toContain(errors['PP-012']);
    expect(text).not.toContain('PP-012');
    expect(host!.querySelector('[data-testid="confirm"]')).toBeNull();
    expect(done).toBe(0);
  });
  it('shows "unavailable" when the port rejects', async () => {
    mount(port(() => Promise.reject(new Error('down'))), l, () => undefined);
    await click(btn(m.publish));
    await click(btn(m.publishConfirm.confirm));
    expect(host!.textContent).toContain(errors.unavailable);
  });
  it('shows the success line and reloads once on success', async () => {
    let done = 0;
    mount(port(async () => ({ ok: true })), l, () => { done += 1; });
    await click(btn(m.publish));
    await click(btn(m.publishConfirm.confirm));
    expect(host!.textContent).toContain(m.done.published);
    expect(done).toBe(1);
  });
  it('still tells the screen about a success when the detail closed during the request', async () => {
    let done = 0;
    let release: (r: { ok: true }) => void = () => undefined;
    mount(port(() => new Promise((r) => { release = r; })), l, () => { done += 1; });
    await click(btn(m.publish));
    await click(btn(m.publishConfirm.confirm));
    act(() => root!.unmount());
    root = null;
    await act(async () => release({ ok: true }));
    expect(done).toBe(1);
  });
});

describe.each(['en', 'ar'] as const)('the real port (%s)', (l) => {
  const m = messages[l].console.packs;
  const typed = (value: string) => act(async () => {
    const field = host!.querySelector<HTMLInputElement>('[data-testid="confirm"] input')!;
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(field, value);
    field.dispatchEvent(new Event('input', { bubbles: true }));
  });
  it('asks for a code, sends nothing without one, and forgets it after one use', async () => {
    const sent: string[] = [];
    mount({ ...port(async (_, code) => { sent.push(code); return { ok: false, code: 'step_up_failed' }; }), live: true }, l, () => undefined);
    await click(btn(m.publish));
    expect(host!.textContent).toContain(m.stepUp.code);
    for (const bad of ['', '12345', 'abcdef']) {
      await typed(bad);
      expect(btn(m.publishConfirm.confirm).disabled).toBe(true);
    }
    await typed('١٢٣٤٥٦'); // an Arabic keyboard
    await click(btn(m.publishConfirm.confirm));
    expect(sent).toEqual(['123456']);
    expect(host!.textContent).toContain((m.errors as Record<string, string>).step_up_failed);
    await click(btn(m.publish));
    expect(host!.querySelector<HTMLInputElement>('[data-testid="confirm"] input')!.value).toBe('');
  });
});

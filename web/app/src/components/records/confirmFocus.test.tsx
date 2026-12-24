// @vitest-environment jsdom
// QA-014: a confirm step puts focus on its question, so the key press that opens it cannot also confirm it (record writes and
// import use ConfirmWrite; the payroll run has its own approval step).
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, useState, type ReactElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages, type Locale } from '../../i18n';
import { accessFor } from '../payroll/access';
import { RunRecord } from '../payroll/PayrollViews';
import { ConfirmWrite } from './ConfirmWrite';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
afterEach(() => { act(() => root?.unmount()); document.body.innerHTML = ''; root = null; });

async function mount(node: ReactElement, locale: Locale) {
  const host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  await act(async () => root!.render(<NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">{node}</NextIntlClientProvider>));
}
const button = (label: string) => [...document.querySelectorAll('button')].find((b) => b.textContent === label)!;
const dialog = () => document.querySelector<HTMLElement>('[role="dialog"]');
const text = (id: string | null | undefined) => (id ? document.getElementById(id)?.textContent : undefined);
const press = (el: HTMLElement) => act(async () => { el.focus(); el.click(); });
const key = async (name: string, init: KeyboardEventInit = {}) => {
  const event = new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true, ...init });
  await act(async () => void document.activeElement!.dispatchEvent(event));
  return event;
};
/** One Enter keydown as a browser handles it: a focused button that does not cancel the key is clicked, on repeats too. */
const enter = (repeat = false) => act(async () => {
  const el = document.activeElement as HTMLElement;
  const free = el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', repeat, bubbles: true, cancelable: true }));
  if (free && el instanceof HTMLButtonElement) el.click();
});
const hold = async (el: HTMLElement) => {
  act(() => el.focus());
  await enter();
  for (let i = 0; i < 3; i += 1) await enter(true);
};

function Asked({ onConfirm, busy }: { onConfirm: () => void; busy?: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)}>ask</button>
      {open ? <ConfirmWrite actionLabel="Submit" entityLabel="Sales order" recordId="SO-00001" risk="R2" sensitive changes={[]} busy={busy} onConfirm={onConfirm} onCancel={() => setOpen(false)} /> : null}
    </>
  );
}

describe.each(['en', 'ar'] as const)('record confirm step (%s)', (l) => {
  const m = messages[l].records.confirm;

  it('a held Enter opens it and writes nothing; focus is on the title that names the dialog', async () => {
    const written = vi.fn();
    await mount(<Asked onConfirm={written} />, l);
    await hold(button('ask'));
    expect(written).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(dialog()!.querySelector('h2'));
    expect(document.activeElement!.id).toBe(dialog()!.getAttribute('aria-labelledby'));
    // control: a new press on the confirm button does write
    act(() => button(m.confirm).focus());
    await enter();
    expect(written).toHaveBeenCalledTimes(1);
  });

  it('keeps Tab inside: Shift+Tab from the title goes to the last button', async () => {
    await mount(<Asked onConfirm={() => {}} />, l);
    await press(button('ask'));
    expect((await key('Tab', { shiftKey: true })).defaultPrevented).toBe(true);
    expect(document.activeElement).toBe(button(m.back));
    expect((await key('Tab')).defaultPrevented).toBe(true);
    expect(document.activeElement).toBe(button(m.confirm));
  });

  it.each([
    ['Back', () => press(button(m.back))],
    ['Escape', () => key('Escape')],
  ])('%s closes it, writes nothing and returns focus to the button that opened it', async (_, close) => {
    const written = vi.fn();
    await mount(<Asked onConfirm={written} />, l);
    await press(button('ask'));
    await close();
    expect(dialog()).toBeNull();
    expect(written).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(button('ask'));
  });
});

describe.each(['en', 'ar'] as const)('payroll approval step (%s)', (l) => {
  const m = messages[l].payroll.approval;
  const screen = () => <RunRecord access={accessFor(['owner'])} id="qa-2026-12" />;

  it('a held Enter opens it and approves nothing; focus is on the question', async () => {
    await mount(screen(), l);
    await hold(button(m.approve));
    expect(document.body.textContent).not.toContain(m.approvedNow);
    expect(document.activeElement!.tagName).toBe('P');
    expect(document.activeElement!.nextElementSibling!.contains(button(m.confirmApprove))).toBe(true);
    // control: a new press on the confirm button does approve
    act(() => button(m.confirmApprove).focus());
    await enter();
    expect(document.body.textContent).toContain(m.approvedNow);
  });

  it('Cancel approves nothing and leaves focus on a button of the card; Escape does nothing', async () => {
    await mount(screen(), l);
    await press(button(m.approve));
    await key('Escape');
    expect(button(m.confirmApprove)).toBeDefined();
    await press(button(m.cancel));
    expect(button(m.confirmApprove)).toBeUndefined();
    expect(document.body.textContent).not.toContain(m.approvedNow);
    // the pressed button is reused as "Send back", as before this change
    expect(document.activeElement).toBe(button(m.sendBack));
  });
});

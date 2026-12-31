// @vitest-environment jsdom
// WEB-047: what each button of the approval card does once pressed. The held key on the approval question is in
// records/confirmFocus.test.tsx.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages, type Locale } from '../../i18n';
import { accessFor } from './access';
import { RunRecord } from './PayrollViews';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
afterEach(() => { act(() => root?.unmount()); document.body.innerHTML = ''; root = null; });

async function mount(locale: Locale) {
  const host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  await act(async () => root!.render(
    <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
      <RunRecord access={accessFor(() => true, ['owner'])} id="qa-2026-12" />
    </NextIntlClientProvider>,
  ));
}
const button = (label: string) => [...document.querySelectorAll('button')].find((b) => b.textContent === label)!;
const press = (label: string) => act(async () => { button(label).focus(); button(label).click(); });
const type = (value: string) => act(async () => {
  const input = document.querySelector('input')!;
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, value);
  input.dispatchEvent(new Event('input', { bubbles: true }));
});
const text = () => document.body.textContent;

describe.each(['en', 'ar'] as const)('payroll decision (%s)', (l) => {
  const m = messages[l].payroll.approval;
  const status = messages[l].payroll.status;

  it('approves only on the second, confirming button, which is a new element', async () => {
    await mount(l);
    const first = button(m.approve);
    await press(m.approve);
    expect(text()).not.toContain(m.approvedNow);
    expect(button(m.confirmApprove)).not.toBe(first);
    await press(m.confirmApprove);
    expect(text()).toContain(m.approvedNow);
    expect(text()).toContain(status.approved);
    expect(document.activeElement!.textContent).toContain(m.approvedNow);
    expect(document.querySelectorAll('button')).toHaveLength(0);
  });

  it('a double-click that lands on the confirming button approves nothing', async () => {
    await mount(l);
    await press(m.approve);
    const click = (detail: number) => act(async () => { button(m.confirmApprove).dispatchEvent(new MouseEvent('click', { bubbles: true, detail })); });
    await click(2);
    await click(3);
    expect(text()).not.toContain(m.approvedNow);
    expect(text()).toContain(status.awaiting_approval);
    // control: a click of its own approves
    await click(1);
    expect(text()).toContain(m.approvedNow);
  });

  it('says in words that the reason is required', async () => {
    await mount(l);
    await press(m.sendBack);
    expect(document.querySelector('label')!.textContent).toBe(`${m.reason} ${m.required}`);
    expect(document.querySelector('input')!.required).toBe(true);
  });

  it('lets the reason box fill the card, up to a readable width', async () => {
    await mount(l);
    await press(m.sendBack);
    expect(document.querySelector('input')!.parentElement!.className).toMatch(/reason/);
    const css = readFileSync(join(__dirname, 'Payroll.module.css'), 'utf8');
    expect(css).toMatch(/\.reason \{[^}]*justify-self: stretch;[^}]*max-inline-size: var\(--measure\);/);
  });

  it('cancel approves nothing and returns focus to Approve', async () => {
    await mount(l);
    await press(m.approve);
    await press(m.cancel);
    expect(text()).not.toContain(m.approvedNow);
    expect(text()).toContain(status.awaiting_approval);
    expect(document.activeElement).toBe(button(m.approve));
  });

  it('sends nothing back without a reason', async () => {
    await mount(l);
    await press(m.sendBack);
    expect(button(m.sendBack).disabled).toBe(true);
    await type('   ');
    expect(button(m.sendBack).disabled).toBe(true);
    await press(m.sendBack);
    expect(text()).not.toContain(m.returnedNow);
  });

  it('sends back with the reason and approves nothing', async () => {
    await mount(l);
    await press(m.sendBack);
    await type('Check the loan');
    await press(m.sendBack);
    expect(text()).toContain(m.returnedNow);
    expect(text()).toContain('Check the loan');
    expect(text()).toContain(status.returned);
    expect(text()).not.toContain(m.approvedNow);
  });

  it('cancel on send back returns focus to Send back', async () => {
    await mount(l);
    await press(m.sendBack);
    await press(m.cancel);
    expect(text()).not.toContain(m.returnedNow);
    expect(document.activeElement).toBe(button(m.sendBack));
  });

  it('cancel on send back empties the reason, so it is not sent on the next opening', async () => {
    await mount(l);
    await press(m.sendBack);
    await type('Check the loan');
    await press(m.cancel);
    await press(m.sendBack);
    expect(document.querySelector('input')!.value).toBe('');
    expect(button(m.sendBack).disabled).toBe(true);
  });

  it('a double-click that lands on the confirming Send back sends nothing', async () => {
    await mount(l);
    await press(m.sendBack);
    await type('Check the loan');
    const click = (detail: number) => act(async () => { button(m.sendBack).dispatchEvent(new MouseEvent('click', { bubbles: true, detail })); });
    await click(2);
    await click(3);
    expect(text()).not.toContain(m.returnedNow);
    // control: a click of its own sends it back
    await click(1);
    expect(text()).toContain(m.returnedNow);
  });
});

it('names the currency in the heading over the people, short enough for a phone', () => {
  // The heading is as wide as the table: a longer one pushes the currency out of view on a phone.
  expect(messages.en.payroll.runs.linesIn).toBe('People, amounts in {currency}');
  expect(messages.ar.payroll.runs.linesIn).toBe('الموظفون، المبالغ بعملة {currency}');
});

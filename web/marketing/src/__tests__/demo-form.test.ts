// @vitest-environment jsdom
import { createElement } from 'react';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import en from '../../messages/en.json';
import { DemoForm, type DemoFormText } from '../components/site/DemoForm';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const f = en.contactPage.form;
const text = f as unknown as DemoFormText;

function mount() {
  const host = document.createElement('div');
  document.body.appendChild(host);
  const root = createRoot(host);
  act(() => { root.render(createElement(DemoForm, { text, email: 'hello@seshna.com', privacyHref: '/en/legal/privacy/', locale: 'en' })); });
  return { host, root };
}
function type(el: HTMLElement, value: string) {
  const proto = el instanceof HTMLSelectElement ? HTMLSelectElement.prototype : el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  act(() => { Object.getOwnPropertyDescriptor(proto, 'value')!.set!.call(el, value); el.dispatchEvent(new Event(el instanceof HTMLSelectElement ? 'change' : 'input', { bubbles: true })); });
}
beforeEach(() => { vi.stubGlobal('location', { href: '' }); });
const $ = (id: string) => document.getElementById(id) as HTMLInputElement;

afterEach(() => { document.body.innerHTML = ''; vi.unstubAllGlobals(); });

describe('DemoForm', () => {
  it('keeps the form and what was typed after a valid submit and moves focus to the status message', () => {
    const { host } = mount();
    type($('demo-name'), 'Sara Ali'); type($('demo-email'), 'sara@example.com'); type($('demo-company'), 'Example Trading');
    type($('demo-size'), '11-50'); type($('demo-country'), 'sa'); type($('demo-message'), 'Stock and invoices');
    act(() => { host.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })); });
    expect(host.querySelector('form')).not.toBeNull();
    expect($('demo-name').value).toBe('Sara Ali');
    expect($('demo-message').value).toBe('Stock and invoices');
    const status = host.querySelector('[role="status"]') as HTMLElement;
    expect(status.textContent).toContain(f.successTitle);
    expect(document.activeElement).toBe(status);
  });

  it('shows a plain error on the message and opens nothing when it is too long, even with emoji', () => {
    const { host } = mount();
    type($('demo-name'), 'Sara Ali'); type($('demo-email'), 'sara@example.com'); type($('demo-company'), 'Example Trading');
    type($('demo-size'), '11-50'); type($('demo-country'), 'sa'); type($('demo-language'), 'en');
    expect(() => type($('demo-message'), '😀'.repeat(900))).not.toThrow();
    expect(host.textContent).toMatch(/too long to send by email/);
    act(() => { host.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })); });
    expect(host.querySelector('[role="status"]')).toBeNull();
    expect(host.querySelector('#demo-message-error')).not.toBeNull();
  });
});

// @vitest-environment jsdom
// WEB-037: client behaviour (approval withdrawal, focus after a row moves) needs a DOM.
import { afterEach, describe, expect, it } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import en from '../../../messages/en.json';
import { Builder } from './Builder';
import { templates } from './fixture';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let host: HTMLElement | null = null;
afterEach(() => { act(() => root?.unmount()); host?.remove(); root = null; host = null; });

const T = en.emailBuilder;
function mount() {
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  act(() => root!.render(
    <NextIntlClientProvider locale="en" messages={{ emailBuilder: T, shell: en.shell }} timeZone="UTC">
      <Builder initial={templates[0]!} userName="Sample Person" roleIds={['owner']} />
    </NextIntlClientProvider>,
  ));
}
const buttons = () => [...host!.querySelectorAll('button')];
const byText = (text: string) => buttons().find((b) => b.textContent === text)!;
const byLabel = (start: string) => buttons().filter((b) => b.getAttribute('aria-label')?.startsWith(start));
const click = (el: Element) => act(() => { (el as HTMLElement).click(); });
function type(el: Element, value: string) {
  const proto = el.tagName === 'SELECT' ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  act(() => {
    Object.getOwnPropertyDescriptor(proto, 'value')!.set!.call(el, value);
    el.dispatchEvent(new Event(el.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true }));
  });
}
const input = (label: string) =>
  document.getElementById([...host!.querySelectorAll('label')].find((l) => l.textContent === label)!.htmlFor)!;

describe('email builder behaviour', () => {
  it('keeps a withdrawn approval withdrawn when the edit is undone', () => {
    mount();
    click(byText(T.step.send));
    type(input(T.send.segment), 'contacts_with_mobile');
    // A Sunday far enough ahead to stay in the future.
    type(input(T.send.date), '2099-01-04');
    type(input(T.send.time), '11:00');
    click(byText(T.send.request));
    expect(host!.textContent).toContain(T.send.requested);
    click(byText(T.step.design));
    const subject = input(T.inspector.subject) as HTMLInputElement;
    const before = subject.value;
    type(subject, `${before}!`);
    type(subject, before);
    expect(host!.textContent).toContain(T.send.withdrawn);
    expect(host!.textContent).not.toContain(T.status.waiting);
  });
  it('keeps the keyboard on a block that moves or goes', () => {
    mount();
    const down = byLabel('Move down')[0]!;
    const label = down.getAttribute('aria-label')!;
    down.focus();
    click(down);
    expect(document.activeElement?.getAttribute('aria-label')).toBe(label);
    expect(host!.querySelector('[role="status"]')!.textContent).toContain('position 2 of 3');
    const remove = byLabel('Remove')[0]!;
    remove.focus();
    click(remove);
    expect(document.activeElement?.getAttribute('data-control')).toBe('name');
  });
  it('duplicates a block next to the original and keeps the keyboard on the copy', () => {
    mount();
    const rows = () => host!.querySelectorAll('li[data-row]').length;
    const before = rows();
    const dup = byLabel('Duplicate')[0]!;
    dup.focus();
    click(dup);
    expect(rows()).toBe(before + 1);
    expect(document.activeElement?.getAttribute('data-control')).toBe('name');
    const ids = [...host!.querySelectorAll('li[data-row]')].map((r) => r.getAttribute('data-row'));
    const focusedRow = (document.activeElement as HTMLElement).closest('li')!.getAttribute('data-row');
    expect(focusedRow).toBe(ids[1]);
    expect(focusedRow).not.toBe(ids[0]);
    expect(host!.querySelector('[role="status"]')!.textContent).toContain('duplicated at position 2');
  });
  it('disables Duplicate at the block limit and enables it again after a remove', () => {
    mount();
    const dups = () => byLabel('Duplicate');
    for (let i = 0; i < 100 && !dups()[0]!.disabled; i += 1) click(dups()[0]!);
    expect(host!.querySelectorAll('li[data-row]')).toHaveLength(40);
    expect(dups().every((b) => b.disabled)).toBe(true);
    click(byLabel('Remove')[0]!);
    expect(dups().every((b) => !b.disabled)).toBe(true);
  });
});

// @vitest-environment jsdom
// WEB-037: client behaviour (approval withdrawal, focus after a row moves) needs a DOM.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import ar from '../../../messages/ar.json';
import en from '../../../messages/en.json';
import { Builder } from './Builder';
import { MAX_BLOCKS, savedBlocks, subjectTest, templates, type Block } from './fixture';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let host: HTMLElement | null = null;
afterEach(() => { act(() => root?.unmount()); host?.remove(); root = null; host = null; });

const T = en.emailBuilder;
function mount({ initial = templates[0]!, roleIds = ['owner'], locale = 'en' as 'ar' | 'en' } = {}) {
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  show(initial, roleIds, locale);
}
function show(initial = templates[0]!, roleIds = ['owner'], locale: 'ar' | 'en' = 'en') {
  act(() => root!.render(
    <NextIntlClientProvider locale={locale} messages={{ emailBuilder: (locale === 'ar' ? ar : en).emailBuilder, shell: (locale === 'ar' ? ar : en).shell }} timeZone="UTC">
      <Builder initial={initial} userName="Sample Person" roleIds={roleIds} />
    </NextIntlClientProvider>,
  ));
}
const buttons = () => [...host!.querySelectorAll('button')];
const byText = (text: string) => buttons().find((b) => b.textContent === text)!;
const byLabel = (start: string) => buttons().filter((b) => b.getAttribute('aria-label')?.startsWith(start));
const click = (el: Element) => act(() => { (el as HTMLElement).click(); });
function type(el: Element, value: string) {
  const proto = el.tagName === 'SELECT' ? HTMLSelectElement.prototype : el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  act(() => {
    Object.getOwnPropertyDescriptor(proto, 'value')!.set!.call(el, value);
    el.dispatchEvent(new Event(el.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true }));
  });
}
const input = (label: string) =>
  document.getElementById([...host!.querySelectorAll('label')].find((l) => l.textContent === label)!.htmlFor)!;

const rowIds = () => [...host!.querySelectorAll('li[data-row]')].map((r) => r.getAttribute('data-row'));
const list = () => host!.querySelector('ol')!;
const chip = (text: string) => buttons().find((b) => b.getAttribute('draggable') === 'true' && b.textContent === text)!;
/** jsdom has no DragEvent; every row measures 0, so a pointer at -10 is above the first row and at 10 below the last. */
function drag(el: Element, type: string, init: MouseEventInit = {}, dropEffect = 'move') {
  const sent: string[] = [];
  const event = new MouseEvent(type, { bubbles: true, cancelable: true, ...init });
  Object.defineProperty(event, 'dataTransfer', { value: { setData: (kind: string) => sent.push(kind), dropEffect } });
  act(() => { el.dispatchEvent(event); });
  return sent;
}
/** A complete request on the send step; 2099-01-04 is a Sunday. */
function fillPlan(date = '2099-01-04') {
  click(byText(T.step.send));
  type(input(T.send.segment), 'contacts_with_mobile');
  type(input(T.send.date), date);
  type(input(T.send.time), '11:00');
}
const request = () => byText(T.send.request) as HTMLButtonElement;

describe('email builder drag and drop', () => {
  it('drags rows and palette blocks as a private type that no text field accepts', () => {
    mount();
    for (const el of [host!.querySelector('li[data-row]')!, chip(T.type.text)]) {
      expect(drag(el, 'dragstart')).toEqual(['application/x-email-block']);
      drag(el, 'dragend');
    }
  });
  it('moves a dragged row to where it is dropped', () => {
    mount();
    const before = rowIds();
    drag(host!.querySelector('li[data-row]')!, 'dragstart');
    drag(list(), 'dragover', { clientY: 10 });
    drag(list(), 'drop', { clientY: 10 });
    expect(rowIds()).toEqual([...before.slice(1), before[0]]);
  });
  it('adds a block dropped from the palette at the drop place', () => {
    mount();
    const before = rowIds();
    drag(chip(T.type.divider), 'dragstart');
    drag(list(), 'drop', { clientY: -10 });
    expect(rowIds()).toEqual(['divider_1', ...before]);
  });
  it('keeps a waiting approval when a block is dropped back where it was', () => {
    mount();
    fillPlan();
    click(request());
    click(byText(T.step.design));
    const last = [...host!.querySelectorAll('li[data-row]')].at(-1)!;
    drag(last, 'dragstart');
    drag(list(), 'drop', { clientY: 10 });
    expect(host!.textContent).toContain(T.status.waiting);
    expect(host!.textContent).not.toContain(T.send.withdrawn);
  });
  it('announces a row moved by drag, and says nothing when it lands where it was', () => {
    mount();
    const status = () => host!.querySelector('[role="status"]')!.textContent;
    const last = [...host!.querySelectorAll('li[data-row]')].at(-1)!;
    drag(last, 'dragstart');
    drag(list(), 'drop', { clientY: 10 });
    expect(status()).toBe('');
    const first = host!.querySelector('li[data-row]')!;
    const name = first.querySelector('button[aria-label^="Move down"]')!.getAttribute('aria-label')!.slice('Move down: '.length);
    drag(first, 'dragstart');
    drag(list(), 'drop', { clientY: 10 });
    expect(status()).toBe(`${name} moved to position 3 of 3`);
  });
  it('hides the landing place when the pointer leaves the list, and keeps it between rows', () => {
    mount();
    const marked = () => list().className.includes('dropEnd') || Boolean(host!.querySelector('li[class*="dropBefore"]'));
    drag(chip(T.type.text), 'dragstart');
    drag(list(), 'dragover', { clientY: 10 });
    expect(marked()).toBe(true);
    drag(list().querySelector('li')!, 'dragleave', { relatedTarget: list().querySelectorAll('li')[1] });
    expect(marked()).toBe(true);
    drag(list(), 'dragleave', { relatedTarget: document.body });
    expect(marked()).toBe(false);
  });
});

describe('email builder send request', () => {
  const status = () => host!.querySelector('[role="status"]')!.textContent;
  const fault = (start: string) => buttons().find((b) => b.textContent!.includes(start))!;
  it('leads from a fault to the block and the field, whichever block was open', () => {
    mount();
    click(byText(T.languages.ar));
    click([...host!.querySelectorAll('li[data-row] button[data-control="name"]')][1]!);
    type(host!.querySelector('textarea[data-field="text"]')!, '');
    click(byText(T.languages.en));
    click(byText(T.step.send));
    const link = fault('block 2 (Text): fix Text');
    expect(link.textContent).toContain(T.languages.ar);
    click(link);
    expect(document.activeElement?.getAttribute('data-field')).toBe('text');
    expect(document.activeElement?.getAttribute('aria-invalid')).toBe('true');
    expect(byText(T.languages.ar).getAttribute('aria-pressed')).toBe('true');
    expect(host!.querySelector('button[aria-pressed="true"][data-control="name"]')!.closest('li')!.getAttribute('data-row')).toBe('body');
  });
  it('leads from a fault in the subject to the message settings', () => {
    mount();
    type(input(T.inspector.subject), '');
    click([...host!.querySelectorAll('li[data-row] button[data-control="name"]')][0]!);
    click(byText(T.step.send));
    click(fault('message settings: fix Subject'));
    expect(document.activeElement?.getAttribute('data-field')).toBe('subject');
  });
  it('puts the field a fault leads to in the middle of the screen, clear of the bar at the bottom', () => {
    const scrolled = vi.fn();
    HTMLElement.prototype.scrollIntoView = function (this: HTMLElement, how) { scrolled(this.dataset.field, how); };
    try {
      mount();
      type(input(T.inspector.subject), '');
      click(byText(T.step.send));
      click(fault('message settings: fix Subject'));
      expect(scrolled).toHaveBeenCalledWith('subject', { block: 'center' });
    } finally {
      delete (HTMLElement.prototype as Partial<HTMLElement>).scrollIntoView;
    }
  });
  it('drops the "nothing changed" line once something changes', () => {
    mount();
    const add = chip(T.type.text);
    drag(add, 'dragstart');
    drag(add, 'dragend', {}, 'none');
    click(add);
    expect(host!.textContent).not.toContain(T.blocks.notDropped);
    expect(host!.textContent).toContain(T.blocks.addHint);
  });
  it('shows the whole name of a saved block in its panel', () => {
    mount();
    click(byText(T.languages.ar));
    click(host!.querySelector('li[data-row="header"] button[data-control="name"]')!);
    expect(host!.querySelector(`[aria-label="${T.inspector.region}"]`)!.textContent).toContain(savedBlocks[0]!.labels.en);
  });
  it('announces an added block', () => {
    mount();
    click(chip(T.type.divider));
    expect(status()).toBe('Divider added at position 4 of 4');
  });
  it('keeps the keyboard and says why when the last free place is used', () => {
    const almost = Array.from({ length: MAX_BLOCKS - 1 }, (_, i): Block => ({ id: `divider_x${i}`, type: 'divider' }));
    const offer = templates[0]!;
    mount({ initial: { ...offer, variants: offer.variants.map((v) => ({ ...v, blocks: almost })) } });
    const add = chip(T.type.divider);
    add.focus();
    click(add);
    expect(document.activeElement?.closest('li')?.getAttribute('data-row')).toBe('divider_1');
    expect(host!.textContent).toContain(T.blocks.full.replace('{max}', String(MAX_BLOCKS)));
  });
  it('says so when a dragged block lands nowhere', () => {
    mount();
    const add = chip(T.type.text);
    drag(add, 'dragstart');
    drag(add, 'dragend', {}, 'none');
    expect(status()).toBe(T.blocks.notDropped);
    expect([...host!.querySelectorAll('p')].some((x) => x.textContent === T.blocks.notDropped)).toBe(true);
    drag(add, 'dragstart');
    drag(add, 'dragend');
    expect(host!.textContent).toContain(T.blocks.addHint);
  });
  it('empties the live region before saying the same thing again, so it is heard twice', () => {
    vi.useFakeTimers();
    try {
      mount();
      const add = chip(T.type.text);
      const miss = () => { drag(add, 'dragstart'); drag(add, 'dragend', {}, 'none'); };
      miss();
      expect(status()).toBe(T.blocks.notDropped);
      miss();
      expect(status()).toBe('');
      act(() => { vi.runAllTimers(); });
      expect(status()).toBe(T.blocks.notDropped);
      // A newer message is not overwritten by one still waiting.
      miss();
      click(chip(T.type.divider));
      act(() => { vi.runAllTimers(); });
      expect(status()).toContain('added at position');
    } finally {
      vi.useRealTimers();
    }
  });
  it('says only that nothing changed when a drag ends nowhere, by Escape or outside the list', () => {
    expect(en.emailBuilder.blocks.notDropped).toBe('Nothing changed.');
    expect(ar.emailBuilder.blocks.notDropped).toBe('لم يتغير شيء.');
  });
  it.each([
    ['segment', T.send.segment, 'contacts_with_mobile'],
    ['date', T.send.date, '2099-01-11'],
    ['time', T.send.time, '12:00'],
  ])('locks the %s while an approval waits, and a change that gets through withdraws it', (_, label, other) => {
    mount();
    fillPlan();
    // A different segment from the one asked for.
    if (label === T.send.segment) other = [...(input(label) as HTMLSelectElement).options].at(-1)!.value;
    if (label === T.send.segment) expect(other).not.toBe((input(label) as HTMLSelectElement).value);
    click(request());
    expect((input(label) as HTMLInputElement).disabled).toBe(true);
    type(input(label), other);
    expect(host!.textContent).toContain(T.send.withdrawn);
    expect(host!.textContent).not.toContain(T.status.waiting);
  });
  it('follows the screen language until a person picks the email language', () => {
    mount({ locale: 'ar' });
    show(templates[0]!, ['owner'], 'en');
    expect(byText(T.languages.en).getAttribute('aria-pressed')).toBe('true');
  });
  it('writes a new block in the language of the email, not of the screen', () => {
    const real = ar.emailBuilder.newBlock.text;
    ar.emailBuilder.newBlock.text = 'كلمات من ملف الرسائل';
    try {
      mount();
      click(byText(T.languages.ar));
      click(chip(T.type.text));
      expect(host!.querySelector('textarea[data-field="text"]')!.textContent).toBe('كلمات من ملف الرسائل');
    } finally {
      ar.emailBuilder.newBlock.text = real;
    }
  });
  it('adds a block from the palette by click', () => {
    mount();
    const before = rowIds();
    click(chip(T.type.divider));
    expect(rowIds()).toEqual([...before, 'divider_1']);
  });
  it('offers only the segments the role may see', () => {
    const options = () => (input(T.send.segment) as HTMLSelectElement).options.length;
    mount();
    click(byText(T.step.send));
    expect(options()).toBeGreaterThan(1);
    act(() => root!.unmount());
    host!.remove();
    mount({ roleIds: ['no_such_role'] });
    click(byText(T.step.send));
    expect(options()).toBe(1);
  });
  it('stays disabled for a past date', () => {
    mount();
    fillPlan();
    expect(request().disabled).toBe(false);
    type(input(T.send.time), '21:00');
    expect(request().disabled).toBe(true);
    type(input(T.send.time), '11:00');
    type(input(T.send.date), '2000-01-02');
    expect(request().disabled).toBe(true);
    expect(host!.textContent).toContain(T.send.missing.past);
  });
  it('stays disabled while a field is invalid', () => {
    mount();
    type(input(T.inspector.subject), '');
    fillPlan();
    expect(request().disabled).toBe(true);
    expect((byText(T.test.button) as HTMLButtonElement).disabled).toBe(true);
    expect(host!.textContent).toContain(T.send.missing.content.replace('{languages}', `\u2068${T.languages.en}\u2069`));
  });
  it('shows the requester every subject the test will send, in both languages', () => {
    mount();
    click(byText(T.step.send));
    for (const s of subjectTest.subjects) {
      for (const lang of ['ar', 'en'] as const) {
        expect(host!.querySelector(`li bdi[lang="${lang}"]`)).not.toBeNull();
        expect(host!.textContent).toContain(s[lang]);
      }
    }
    expect(subjectTest.subjects).toHaveLength(subjectTest.variants);
  });
});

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
    const almost = Array.from({ length: MAX_BLOCKS - 1 }, (_, i): Block => ({ id: `divider_${i + 1}`, type: 'divider' }));
    const offer = templates[0]!;
    mount({ initial: { ...offer, variants: offer.variants.map((v) => ({ ...v, blocks: almost })) } });
    const dups = () => byLabel('Duplicate');
    click(dups()[0]!);
    expect(host!.querySelectorAll('li[data-row]')).toHaveLength(40);
    expect(dups().every((b) => b.disabled)).toBe(true);
    click(byLabel('Remove')[0]!);
    expect(dups().every((b) => !b.disabled)).toBe(true);
  });
});

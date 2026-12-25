// @vitest-environment jsdom
// WEB-029: the mounted table measures itself, opens a row while its first column is held, and keeps focus in sight.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { Table } from './Table';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let host: HTMLElement;
let wide = 600;
const disconnect = vi.fn();
const sizes: Record<string, () => number> = { scrollWidth: () => wide, clientWidth: () => 300 };

beforeEach(() => {
  wide = 600;
  disconnect.mockClear();
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect = disconnect; });
  for (const [name, get] of Object.entries(sizes)) Object.defineProperty(HTMLElement.prototype, name, { configurable: true, get });
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({ width: 90 } as DOMRect);
  host = document.body.appendChild(document.createElement('div'));
});
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.innerHTML = '';
  for (const name of Object.keys(sizes)) delete (HTMLElement.prototype as unknown as Record<string, unknown>)[name];
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const opened = vi.fn();
const mount = (marked = true) => {
  opened.mockClear();
  root = createRoot(host);
  act(() =>
    root!.render(
      <Table
        caption="Orders"
        rows={[{ id: 'a' }]}
        rowKey={(r) => r.id}
        columns={[
          { key: 'id', header: 'No.', render: () => <a href="#a" {...(marked ? { 'data-row-link': true } : {})} onClick={(e) => { e.preventDefault(); opened(); }}>A-1</a> },
          { key: 'total', header: 'Total', render: () => <span>100</span> },
          { key: 'do', header: 'Do', render: () => <button type="button">Go</button> },
        ]}
      />,
    ),
  );
  const box = host.querySelector('table')!.parentElement!;
  return { box, total: host.querySelector('tbody span')!, link: host.querySelector('a')!, button: host.querySelector('button')! };
};
const scrollTo = (box: HTMLElement, x: number) =>
  act(() => {
    box.scrollLeft = x;
    box.dispatchEvent(new Event('scroll'));
  });
const click = (el: Element, init: MouseEventInit = {}) => act(() => void el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, ...init })));

describe('a mounted table', () => {
  it('measures itself, takes the keyboard under its caption and lets go on unmount', () => {
    const { box } = mount();
    expect(box.getAttribute('role')).toBe('region');
    expect(box.getAttribute('tabindex')).toBe('0');
    expect(document.getElementById(box.getAttribute('aria-labelledby')!)?.textContent).toBe('Orders');
    act(() => root!.unmount());
    root = null;
    expect(disconnect).toHaveBeenCalled();
  });

  it('opens the row from any cell while the first column is held', () => {
    const { box, total } = mount();
    scrollTo(box, 2);
    expect(box.dataset.pinned).toBe('true');
    click(total);
    expect(opened).toHaveBeenCalledTimes(1);
  });

  it('leaves links, buttons, Alt clicks and selected text alone', () => {
    const { box, total, link, button } = mount();
    scrollTo(box, 2);
    click(link);
    expect(opened).toHaveBeenCalledTimes(1); // once, by the link itself
    opened.mockClear();
    click(button);
    click(total, { altKey: true });
    click(total, { button: 1 });
    vi.stubGlobal('getSelection', () => ({ toString: () => '100' }));
    click(total);
    expect(opened).not.toHaveBeenCalled();
  });

  it.each(['ctrlKey', 'metaKey', 'shiftKey'] as const)('passes a click with %s on to the row link with the key kept', (key) => {
    const { box, total, link } = mount();
    scrollTo(box, 2);
    const got: MouseEvent[] = [];
    link.addEventListener('click', (e) => got.push(e));
    click(total, { [key]: true });
    expect(got).toHaveLength(1);
    expect([got[0]!.ctrlKey, got[0]!.metaKey, got[0]!.shiftKey]).toEqual([key === 'ctrlKey', key === 'metaKey', key === 'shiftKey']);
  });

  it('opens the row link in a new tab on a middle click, and only then', () => {
    const open = vi.fn();
    vi.stubGlobal('open', open);
    const { box, total, link, button } = mount();
    const aux = (el: Element, init: MouseEventInit) => act(() => void el.dispatchEvent(new MouseEvent('auxclick', { bubbles: true, cancelable: true, ...init })));
    aux(total, { button: 1 }); // not held: the link covers the row and takes it itself
    scrollTo(box, 2);
    aux(link, { button: 1 });
    aux(button, { button: 1 });
    aux(total, { button: 2 });
    aux(total, { button: 1, altKey: true });
    expect(open).not.toHaveBeenCalled();
    aux(total, { button: 1 });
    expect(open).toHaveBeenCalledExactlyOnceWith(link.href, '_blank', 'noopener');
    expect(opened).not.toHaveBeenCalled();
  });

  it('keeps the browser from scrolling on a middle press and from selecting on a Shift press, on a held row only', () => {
    const { box, total, link, button } = mount();
    // False when the press's own effect was cancelled.
    const press = (el: Element, init: MouseEventInit) => {
      let kept = true;
      act(() => void (kept = el.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true, ...init }))));
      return kept;
    };
    expect(press(total, { button: 1 })).toBe(true); // not held: the link covers the row
    scrollTo(box, 2);
    expect(press(total, { button: 1 })).toBe(false);
    expect(press(total, { shiftKey: true })).toBe(false);
    // A plain press selects and drags as ever, and so does the right button.
    expect(press(total, {})).toBe(true);
    expect(press(total, { button: 2 })).toBe(true);
    expect(press(total, { button: 1, altKey: true })).toBe(true);
    expect(press(link, { button: 1 })).toBe(true);
    expect(press(button, { shiftKey: true })).toBe(true);
    // Text already selected is still extended with Shift.
    vi.stubGlobal('getSelection', () => ({ toString: () => '100' }));
    expect(press(total, { shiftKey: true })).toBe(true);
    expect(press(total, { button: 1 })).toBe(false);
  });

  it('opens the tab on a middle click while text is selected somewhere on the page', () => {
    const open = vi.fn();
    vi.stubGlobal('open', open);
    const { box, total, link } = mount();
    scrollTo(box, 2);
    vi.stubGlobal('getSelection', () => ({ toString: () => '100' }));
    act(() => void total.dispatchEvent(new MouseEvent('auxclick', { bubbles: true, cancelable: true, button: 1 })));
    expect(open).toHaveBeenCalledExactlyOnceWith(link.href, '_blank', 'noopener');
  });

  it('leaves every press alone in a table without a row link', () => {
    const { box, total } = mount(false);
    scrollTo(box, 2);
    let kept = false;
    act(() => void (kept = total.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true, button: 1 }))));
    expect(kept).toBe(true);
  });

  it('adds no click of its own at the start, or to a table without a row link', () => {
    const start = mount();
    click(start.total);
    expect(opened).not.toHaveBeenCalled();
    act(() => root!.unmount());
    const plain = mount(false);
    scrollTo(plain.box, 2);
    click(plain.total);
    expect(opened).not.toHaveBeenCalled();
  });

  it('brings a link reached by keyboard fully into sight, and stays put for a pointer', () => {
    const { link } = mount();
    const moved = vi.fn();
    link.scrollIntoView = moved;
    let byKeyboard = false;
    link.matches = (s: string) => s === ':focus-visible' && byKeyboard;
    act(() => link.focus());
    expect(moved).not.toHaveBeenCalled();
    act(() => link.blur());
    byKeyboard = true;
    act(() => link.focus());
    expect(moved).toHaveBeenCalledWith({ block: 'nearest', inline: 'nearest' });
  });

  it('leaves every kind of control alone, and still opens from plain cells inside the tab stop', () => {
    const { box, total } = mount();
    scrollTo(box, 2);
    const cell = total.closest('td')!;
    for (const html of [
      '<details><summary>s</summary></details>', '<span role="button">b</span>', '<span role="checkbox">c</span>',
      '<span role="menuitem">m</span>', '<div contenteditable="true">e</div>', '<span tabindex="-1">t</span>',
      '<input type="checkbox">', '<select><option>o</option></select>', '<textarea></textarea>', '<label>l</label>',
    ]) {
      const holder = cell.appendChild(document.createElement('div'));
      holder.innerHTML = html;
      const inner = holder.firstElementChild!;
      // The control itself; for details, the summary inside it.
      click(inner.matches('details') ? inner.firstElementChild! : inner);
      expect(opened, html).not.toHaveBeenCalled();
    }
    // The box around the table has a tabindex of its own, which is not a control in the row.
    expect(box.getAttribute('tabindex')).toBe('0');
    click(total);
    expect(opened).toHaveBeenCalledTimes(1);
  });

  it('keeps the tab stop while the box has the focus and the table stops scrolling, then drops it', () => {
    const { box } = mount();
    act(() => box.focus());
    wide = 300;
    scrollTo(box, 0);
    expect(box.getAttribute('tabindex')).toBe('0');
    expect(box.getAttribute('role')).toBe('region');
    act(() => box.blur());
    expect(box.hasAttribute('tabindex')).toBe(false);
    expect(box.hasAttribute('role')).toBe(false);
  });

  it('keeps the tab stop when only the window loses the focus', () => {
    const { box } = mount();
    act(() => box.focus());
    wide = 300;
    scrollTo(box, 0);
    // A switch to another window reports a blur while the box stays the focused element.
    act(() => void box.dispatchEvent(new FocusEvent('focusout', { bubbles: true })));
    expect(box.getAttribute('tabindex')).toBe('0');
  });

  it('adds no tab stop for focus on something inside a table that fits', () => {
    wide = 300;
    const { box, link } = mount();
    act(() => link.focus());
    expect(box.hasAttribute('tabindex')).toBe(false);
  });
});

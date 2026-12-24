// WEB-029: the shared table on a phone. Says when more is to a side, and keeps the first column in view.
import { describe, expect, it, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { renderToStaticMarkup } from 'react-dom/server';
import { TableView } from './Table';
import { NO_EDGES, tableEdges, watchTable, type TableEdges } from './tableEdges';

const box = (over: Partial<Parameters<typeof tableEdges>[0]> = {}) => ({ scrollLeft: 0, scrollWidth: 600, clientWidth: 300, scrollHeight: 100, clientHeight: 100, ...over });

describe('tableEdges', () => {
  it('says nothing for a table that fits', () => {
    expect(tableEdges(box({ scrollWidth: 300 }), 90)).toEqual(NO_EDGES);
    expect(tableEdges(box({ scrollWidth: 301 }), 90)).toEqual(NO_EDGES); // rounding, not hidden content
  });
  it.each([
    ['left to right', 1],
    ['right to left (scrollLeft runs negative)', -1],
  ])('follows the scroll position, %s', (_n, sign) => {
    expect(tableEdges(box(), 90)).toEqual({ scrolls: true, before: false, after: true, pin: 0 });
    expect(tableEdges(box({ scrollLeft: 120 * sign }), 90)).toEqual({ scrolls: true, before: true, after: true, pin: 90 });
    expect(tableEdges(box({ scrollLeft: 299.5 * sign }), 90)).toEqual({ scrolls: true, before: true, after: false, pin: 90 });
  });
  it('lets the first column go when it would take more than half of the width', () => {
    expect(tableEdges(box({ scrollLeft: 50 }), 150).pin).toBe(150);
    expect(tableEdges(box({ scrollLeft: 50 }), 151).pin).toBe(0);
  });
  it('counts a table that only scrolls downwards as scrolling, with no side signs', () => {
    expect(tableEdges(box({ scrollWidth: 300, scrollHeight: 400 }), 90)).toEqual({ scrolls: true, before: false, after: false, pin: 0 });
  });
});

describe('watchTable', () => {
  const setup = () => {
    const listeners = new Map<string, () => void>();
    const observed: unknown[] = [];
    let resized = () => {};
    const disconnect = vi.fn();
    const table = {};
    const cell = { getBoundingClientRect: () => ({ width: 90 }) };
    const scroller = {
      ...box(),
      firstElementChild: table,
      querySelector: () => cell,
      addEventListener: (k: string, f: () => void) => void listeners.set(k, f),
      removeEventListener: (k: string) => void listeners.delete(k),
    };
    class Observer {
      constructor(f: () => void) {
        resized = f;
      }
      observe(el: unknown) {
        observed.push(el);
      }
      disconnect = disconnect;
    }
    const seen: TableEdges[] = [];
    const stop = watchTable(scroller as unknown as HTMLElement, (e) => seen.push(e), Observer as unknown as typeof ResizeObserver);
    return { listeners, observed, resize: () => resized(), disconnect, table, scroller, seen, stop };
  };
  it('measures at once, on scroll and on a size change of the box or the table', () => {
    const w = setup();
    expect(w.seen.at(-1)).toMatchObject({ after: true, before: false });
    expect(w.observed).toEqual([w.scroller, w.table]);
    w.scroller.scrollLeft = 300;
    w.listeners.get('scroll')!();
    expect(w.seen.at(-1)).toMatchObject({ after: false, before: true, pin: 90 });
    w.scroller.scrollWidth = 300;
    w.scroller.scrollLeft = 0;
    w.resize();
    expect(w.seen.at(-1)).toEqual(NO_EDGES);
  });
  it('lets go of its listeners', () => {
    const w = setup();
    w.stop();
    expect(w.listeners.size).toBe(0);
    expect(w.disconnect).toHaveBeenCalled();
  });
});

describe('TableView', () => {
  const render = (edges: TableEdges) =>
    renderToStaticMarkup(
      <TableView caption="Cap" columns={[{ key: 'id', header: 'No.', rowHeader: true }]} rows={[{ id: 'a' }]} rowKey={(r) => r.id} edges={edges} />,
    );
  it('a table that fits is not a tab stop, not a named region, and has no sign', () => {
    const out = render(NO_EDGES);
    expect(out).not.toMatch(/tabindex|role="region"|aria-labelledby|data-edge|data-pinned/);
  });
  it('a table that scrolls is focusable and named by its caption', () => {
    const out = render({ scrolls: true, before: false, after: true, pin: 0 });
    const id = out.match(/role="region" aria-labelledby="([^"]+)" tabindex="0"/)?.[1];
    expect(id).toBeTruthy();
    expect(out).toContain(`<caption id="${id}"`);
  });
  it('shows a sign only on the side that hides something, out of reach of a screen reader', () => {
    const after = render({ scrolls: true, before: false, after: true, pin: 0 });
    expect(after.match(/data-edge="\w+"/g)).toEqual(['data-edge="after"']);
    expect(after).toMatch(/aria-hidden="true" data-edge="after"/);
    expect(after).toContain('data-icon="pageForward"');
    const both = render({ scrolls: true, before: true, after: true, pin: 90 });
    expect(both.match(/data-edge="\w+"/g)).toEqual(['data-edge="before"', 'data-edge="after"']);
    expect(both).toContain('data-icon="pageBack"');
  });
  it('marks the table as pinned and gives the sign the width of that column', () => {
    const out = render({ scrolls: true, before: true, after: false, pin: 90 });
    expect(out).toContain('data-pinned="true"');
    expect(out).toContain('--table-pin:90px');
    expect(render({ scrolls: true, before: true, after: false, pin: 0 })).not.toContain('data-pinned');
  });
});

describe('Table.module.css on a phone', () => {
  const css = readFileSync(join(__dirname, 'Table.module.css'), 'utf8');
  const screenOnly = css.slice(css.indexOf('@media screen'), css.indexOf('@media print'));
  it('keeps the first column at the logical start while pinned, above the row links and under the header', () => {
    expect(screenOnly).toMatch(/\[data-pinned\] tbody \.cell:first-child:not\(\.emptyCell\)\s*\{[^}]*position: sticky;[^}]*inset-inline-start: 0;[^}]*z-index: 2;[^}]*background: var\(--color-surface\)/);
    expect(screenOnly).toMatch(/\[data-pinned\] thead \.cell:first-child\s*\{[^}]*inset-inline-start: 0;[^}]*z-index: 4/);
    expect(css).toMatch(/thead \.cell \{[^}]*z-index: 3/);
  });
  it('points the fade the other way in right to left', () => {
    expect(css).toMatch(/\[dir='rtl'\] \.after/);
    expect(css).toMatch(/\[dir='rtl'\] \.before/);
  });
  it('prints without signs and draws no shadow', () => {
    expect(css).toMatch(/@media print\s*\{\s*\.more\s*\{\s*display: none/);
    expect(css).not.toContain('shadow');
  });
  it('does not widen its parent, and keeps a wrapping first column narrow enough to hold on a phone', () => {
    expect(css).toMatch(/:where\(\.frame\)\s*\{[^}]*min-inline-size: 0;/);
    expect(css).toMatch(/width < 37\.5rem\)\s*\{\s*\.wrapText:first-child\s*\{[^}]*min-inline-size: calc\(var\(--space-8\) \* 2\)/);
  });
  it('puts the arrow on the top edge, so that it covers no title or header', () => {
    expect(css).toMatch(/\.chip\s*\{[^}]*margin-block-start: calc\(var\(--space-3\) \/ -2\)/);
  });
  it('paints a title above the fades', () => {
    expect(css).toMatch(/\.caption\s*\{[^}]*position: relative;\s*z-index: 6/);
  });
  it('lets a screen hide or size the whole table through its class', () => {
    expect(css).toMatch(/:where\(\.frame\)\s*\{/);
  });
});

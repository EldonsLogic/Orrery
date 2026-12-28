// WEB-029: the shared table on a phone. Says when more is to a side, and keeps the first column in view.
import { describe, expect, it, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { renderToStaticMarkup } from 'react-dom/server';
import { TableView } from './Table';
import { NO_EDGES, tableEdges, watchTable, type TableEdges } from './tableEdges';

const box = (over: Partial<Parameters<typeof tableEdges>[0]> = {}) => ({ scrollLeft: 0, scrollWidth: 600, clientWidth: 300, scrollHeight: 100, clientHeight: 100, offsetWidth: 300, offsetHeight: 100, ...over });

describe('tableEdges', () => {
  it('says nothing for a table that fits', () => {
    expect(tableEdges(box({ scrollWidth: 300 }), 90)).toEqual(NO_EDGES);
    expect(tableEdges(box({ scrollWidth: 301 }), 90)).toEqual(NO_EDGES); // rounding, not hidden content
  });
  it.each([
    ['left to right', 1],
    ['right to left (scrollLeft runs negative)', -1],
  ])('follows the scroll position, %s', (_n, sign) => {
    expect(tableEdges(box(), 90)).toEqual({ ...NO_EDGES, scrolls: true, after: true });
    expect(tableEdges(box({ scrollLeft: 120 * sign }), 90)).toEqual({ ...NO_EDGES, scrolls: true, before: true, after: true, pin: 90 });
    expect(tableEdges(box({ scrollLeft: 299.5 * sign }), 90)).toEqual({ ...NO_EDGES, scrolls: true, before: true, pin: 90 });
  });
  it('lets the first column go when it would take more than half of the width', () => {
    expect(tableEdges(box({ scrollLeft: 50 }), 150).pin).toBe(150);
    expect(tableEdges(box({ scrollLeft: 50 }), 151).pin).toBe(0);
  });
  it('counts a table that only scrolls downwards as scrolling, with no side signs', () => {
    expect(tableEdges(box({ scrollWidth: 300, scrollHeight: 400 }), 90)).toEqual({ ...NO_EDGES, scrolls: true });
  });
  it('measures the room a scroll bar takes, so that the signs end before it', () => {
    expect(tableEdges(box({ offsetWidth: 315, offsetHeight: 112 }), 90)).toMatchObject({ barInline: 15, barBlock: 12 });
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
    const out = render({ ...NO_EDGES, scrolls: true, before: false, after: true, pin: 0 });
    const id = out.match(/role="region" aria-labelledby="([^"]+)" tabindex="0"/)?.[1];
    expect(id).toBeTruthy();
    expect(out).toContain(`<caption id="${id}"`);
  });
  it('shows a sign only on the side that hides something, out of reach of a screen reader', () => {
    const after = render({ ...NO_EDGES, scrolls: true, before: false, after: true, pin: 0 });
    expect(after.match(/data-edge="\w+"/g)).toEqual(['data-edge="after"']);
    expect(after).toMatch(/aria-hidden="true" data-edge="after"/);
    expect(after).toContain('data-icon="pageForward"');
    const both = render({ ...NO_EDGES, scrolls: true, before: true, after: true, pin: 90 });
    expect(both.match(/data-edge="\w+"/g)).toEqual(['data-edge="before"', 'data-edge="after"']);
    expect(both).toContain('data-icon="pageBack"');
  });
  it('marks the table as pinned and gives the sign the width of that column', () => {
    const out = render({ ...NO_EDGES, scrolls: true, before: true, after: false, pin: 90 });
    expect(out).toContain('data-pinned="true"');
    expect(out).toContain('--table-pin:90px');
    expect(render({ ...NO_EDGES, scrolls: true, before: true, after: false, pin: 0 })).not.toContain('data-pinned');
  });
});

describe('TableView with scroll bars', () => {
  it('tells the sheet how much room they take', () => {
    const out = renderToStaticMarkup(<TableView caption="Cap" columns={[]} rows={[]} rowKey={() => 0} edges={{ ...NO_EDGES, scrolls: true, after: true, barBlock: 12, barInline: 15 }} />);
    expect(out).toContain('--table-bar-block:12px');
    expect(out).toContain('--table-bar-inline:15px');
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
  it('points each fade the other way in right to left', () => {
    const towards = (selector: string) => css.match(new RegExp(`(?:^|\\n)${selector} \\{[^}]*linear-gradient\\(to (\\w+)`))?.[1];
    expect([towards('\\.before'), towards('\\.after')]).toEqual(['left', 'right']);
    expect([towards("\\[dir='rtl'\\] \\.before"), towards("\\[dir='rtl'\\] \\.after")]).toEqual(['right', 'left']);
  });
  it('settles: holding the column changes no size, so measuring it gives the same answer', () => {
    const held = [...css.matchAll(/(?<!:not\()(\[data-pinned\][^{}]*)\{([^}]*)\}/g)].flatMap((m) => [...m[2]!.matchAll(/([a-z-]+)\s*:/g)].map((d) => d[1]!));
    const sizeless = ['position', 'inset-inline-start', 'z-index', 'background', 'border-inline-end-color', 'cursor', 'scroll-margin-inline-start'];
    expect(held.filter((p) => !sizeless.includes(p))).toEqual([]);
    expect(screenOnly).toMatch(/\n {2}\.cell:first-child \{\s*border-inline-end: var\(--border-width\) solid transparent;/);
  });
  it('keeps a focused link clear of the held column and the fade, and a held link where it is', () => {
    expect(screenOnly).toMatch(/scroll-padding-inline: calc\(var\(--table-pin, 0px\) \+ var\(--space-4\)\) var\(--space-4\);/);
    expect(screenOnly).toMatch(/\.cell:first-child :is\(a, button\) \{\s*scroll-margin-inline-start: calc\(\(var\(--table-pin, 0px\) \+ var\(--space-4\)\) \* -1\);/);
  });
  it('rounds the fades with the frame and ends them before a scroll bar', () => {
    expect(css).toMatch(/\.after \{[^}]*border-start-end-radius: inherit;\s*border-end-end-radius: inherit;/);
    expect(css).toMatch(/:not\(\[data-pinned\]\) ~ \.before \{[^}]*border-start-start-radius: inherit;\s*border-end-start-radius: inherit;/);
    expect(css).toMatch(/\.more \{[^}]*inset-block: 0 var\(--table-bar-block, 0px\);/);
    expect(css).toMatch(/\.after \{[^}]*inset-inline-end: var\(--table-bar-inline, 0px\);/);
  });
  it('draws the arrow as a mark, not as a button', () => {
    // Rounded, so that no hard corner stands over the frame; no outline and no pointer.
    const chip = css.match(/\.chip \{[^}]*\}/)![0];
    const round = 'border-radius: var(--radius-md);';
    expect(chip).toContain(round);
    expect(chip.replace(round, '')).not.toMatch(/border|cursor/);
  });
  it('prints without signs and draws no shadow', () => {
    expect(css).toMatch(/@media print\s*\{\s*\.more\s*\{\s*display: none/);
    expect(css).not.toContain('shadow');
  });
  it('does not widen its parent, and keeps a wrapping first column narrow enough to hold on a phone', () => {
    expect(css).toMatch(/:where\(\.frame\)\s*\{[^}]*min-inline-size: 0;/);
    expect(css).toMatch(/width < 37\.5rem\)\s*\{\s*\.wrapText:where\(:first-child\)\s*\{[^}]*min-inline-size: calc\(var\(--space-8\) \* 2\)/);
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

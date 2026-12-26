'use client';

import { useEffect, useId, useRef, useState, type CSSProperties, type FocusEvent, type Key, type MouseEvent, type ReactNode, type Ref } from 'react';
import { cx } from './cx';
import { Icon } from './Icon';
import { NO_EDGES, watchTable, type TableEdges } from './tableEdges';
import { VisuallyHidden } from './VisuallyHidden';
import styles from './Table.module.css';

export type TableColumn<Row> = {
  key: string;
  /** Column header, already translated. */
  header: ReactNode;
  /** Right-aligned in LTR, left-aligned in RTL (logical end), with tabular digits. */
  numeric?: boolean;
  /** Render cells of this column as row headers (`<th scope="row">`). Use for the identifying column. */
  rowHeader?: boolean;
  /** The column the rows are sorted by, for assistive technology (aria-sort). */
  sort?: 'ascending' | 'descending';
  /** Let long text wrap instead of widening the table. */
  wrap?: boolean;
  /** Extra class on the column's header and cells (for example to hide a column on narrow screens). */
  className?: string;
  render?: (row: Row) => ReactNode;
};

export type TableProps<Row> = {
  /** Required accessible caption, already translated. */
  caption: ReactNode;
  /** Keep the caption for assistive technology only. */
  captionHidden?: boolean;
  columns: ReadonlyArray<TableColumn<Row>>;
  rows: ReadonlyArray<Row>;
  rowKey: (row: Row, index: number) => Key;
  /** Shown in place of rows when `rows` is empty, already translated. */
  empty?: ReactNode;
  className?: string;
};

export function Table<Row extends Record<string, unknown>>(props: TableProps<Row>) {
  const scroller = useRef<HTMLDivElement>(null);
  const [edges, setEdges] = useState(NO_EDGES);
  useEffect(() => {
    if (!scroller.current || typeof ResizeObserver === 'undefined') return;
    // The same answer keeps the same object, so scrolling does not redraw the table on every pixel.
    return watchTable(scroller.current, (next) => setEdges((last) => (JSON.stringify(last) === JSON.stringify(next) ? last : next)), ResizeObserver);
  }, []);
  return <TableView {...props} edges={edges} scrollerRef={scroller} />;
}

// What in a row answers a click itself. The box around the table has a tabindex too, so a match counts inside the row only.
const OWN_CLICK = 'a, button, input, select, textarea, label, summary, [role="button"], [role="checkbox"], [role="menuitem"], [contenteditable], [tabindex]';

/** The row's link, when a press or click on this spot is one for the link: in its row, and not on a control. */
function rowLinkFor(target: EventTarget) {
  const hit = target as Element;
  const row = hit.closest('tbody tr');
  const own = hit.closest(OWN_CLICK);
  if (!row || (own && row.contains(own))) return null;
  return row.querySelector<HTMLAnchorElement>('a[data-row-link]');
}

// Two presses have an effect of their own that gets in the way of the click. A middle press may start scrolling (Windows),
// and then no click follows. A Shift press selects the text up to it, and the click is taken for a selection; text
// that is already selected is still extended.
function holdPress(e: MouseEvent<HTMLElement>) {
  const shift = e.button === 0 && e.shiftKey && !window.getSelection()?.toString();
  if ((e.button === 1 || shift) && !e.altKey && rowLinkFor(e.target)) e.preventDefault();
}

// A held column is a box of its own, so a row link stretched over the row stops at its edge. This passes a click on the
// rest of the row on to the link marked `data-row-link`, with Ctrl, Cmd or Shift kept, so the browser still opens a new
// tab or window. Links, controls, Alt clicks and selections keep their own.
function followRowLink(e: MouseEvent<HTMLElement>) {
  const middle = e.type === 'auxclick' && e.button === 1;
  if (e.defaultPrevented || (!middle && e.button !== 0) || e.altKey) return;
  const link = rowLinkFor(e.target);
  // A selection means the click was a drag to select. A middle click selects nothing, and its held press keeps an old one.
  if (!link || (!middle && window.getSelection()?.toString())) return;
  const { ctrlKey, metaKey, shiftKey } = e;
  // A click made by a script opens nothing for the middle button (tried in Chrome), so that one opens the address.
  if (middle) window.open(link.href, '_blank', 'noopener');
  else if (ctrlKey || metaKey || shiftKey) link.dispatchEvent(new window.MouseEvent('click', { bubbles: true, cancelable: true, ctrlKey, metaKey, shiftKey }));
  else link.click();
}

// The browser leaves a focused link where it is while part of it shows. By keyboard it is brought fully into sight; a
// pointer focus moves nothing, or the table would slide away from under the click.
function revealFocused(e: FocusEvent<HTMLElement>) {
  if (e.target !== e.currentTarget && e.target.matches(':focus-visible')) e.target.scrollIntoView?.({ block: 'nearest', inline: 'nearest' });
}

/** The table drawn for a given state of its edges. Screens use `Table`, which measures them. */
export function TableView<Row extends Record<string, unknown>>({
  edges,
  scrollerRef,
  caption,
  captionHidden = false,
  columns,
  rows,
  rowKey,
  empty,
  className,
}: TableProps<Row> & { edges: TableEdges; scrollerRef?: Ref<HTMLDivElement> }) {
  const captionId = useId();
  // A box that stops scrolling (a turned phone, a wider window) keeps its tab stop while it holds the focus itself.
  const [focused, setFocused] = useState(false);
  const sizes = Object.entries({ '--table-pin': edges.pin, '--table-bar-block': edges.barBlock, '--table-bar-inline': edges.barInline }).filter(([, px]) => px);
  const cell = (row: Row, c: TableColumn<Row>): ReactNode =>
    c.render ? c.render(row) : (row[c.key] as ReactNode);
  return (
    // The frame holds the signs still while the box inside it scrolls.
    <div className={cx(styles.frame, className)} style={sizes.length ? (Object.fromEntries(sizes.map(([name, px]) => [name, `${px}px`])) as CSSProperties) : undefined}>
      {/* A box that scrolls takes keyboard focus (WCAG 2.1.1) and is named by the caption; one that does not is plain. */}
      <div
        ref={scrollerRef}
        className={styles.wrap}
        data-pinned={edges.pin ? 'true' : undefined}
        onMouseDown={edges.pin ? holdPress : undefined}
        onClick={edges.pin ? followRowLink : undefined}
        onAuxClick={edges.pin ? followRowLink : undefined}
        onFocus={(e) => {
          if (e.target === e.currentTarget) setFocused(true);
          revealFocused(e);
        }}
        onBlur={(e) => {
          // A switch of window blurs the box while it stays the focused element: it keeps the stop.
          if (e.target === e.currentTarget && e.currentTarget.ownerDocument.activeElement !== e.currentTarget) setFocused(false);
        }}
        {...(edges.scrolls || focused ? { role: 'region', 'aria-labelledby': captionId, tabIndex: 0 } : {})}
      >
        <table className={styles.table}>
          {captionHidden ? (
            <caption id={captionId}>
              <VisuallyHidden>{caption}</VisuallyHidden>
            </caption>
          ) : (
            <caption id={captionId} className={styles.caption}>{caption}</caption>
          )}
          <thead>
            <tr>
              {columns.map((c) => (
                <th key={c.key} scope="col" aria-sort={c.sort} className={cx(styles.cell, c.numeric && styles.numeric, c.className)}>
                  {c.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && empty ? (
              <tr>
                <td colSpan={columns.length} className={cx(styles.cell, styles.emptyCell)}>
                  {empty}
                </td>
              </tr>
            ) : (
              rows.map((row, i) => (
                <tr key={rowKey(row, i)}>
                  {columns.map((c) =>
                    c.rowHeader ? (
                      <th key={c.key} scope="row" className={cx(styles.cell, styles.rowHeader, c.numeric && styles.numeric, c.wrap && styles.wrapText, c.className)}>
                        {cell(row, c)}
                      </th>
                    ) : (
                      <td key={c.key} className={cx(styles.cell, c.numeric && styles.numeric, c.wrap && styles.wrapText, c.className)}>
                        {cell(row, c)}
                      </td>
                    ),
                  )}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
      {edges.before && (
        <span className={cx(styles.more, styles.before)} aria-hidden="true" data-edge="before">
          <span className={styles.chip}>
            <Icon name="pageBack" />
          </span>
        </span>
      )}
      {edges.after && (
        <span className={cx(styles.more, styles.after)} aria-hidden="true" data-edge="after">
          <span className={styles.chip}>
            <Icon name="pageForward" />
          </span>
        </span>
      )}
    </div>
  );
}

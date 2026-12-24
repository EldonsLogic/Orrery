'use client';

import { useEffect, useId, useRef, useState, type CSSProperties, type Key, type ReactNode, type Ref } from 'react';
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
  const cell = (row: Row, c: TableColumn<Row>): ReactNode =>
    c.render ? c.render(row) : (row[c.key] as ReactNode);
  return (
    // The frame holds the signs still while the box inside it scrolls.
    <div className={cx(styles.frame, className)} style={edges.pin ? ({ '--table-pin': `${edges.pin}px` } as CSSProperties) : undefined}>
      {/* A box that scrolls takes keyboard focus (WCAG 2.1.1) and is named by the caption; one that does not is plain. */}
      <div
        ref={scrollerRef}
        className={styles.wrap}
        data-pinned={edges.pin ? 'true' : undefined}
        {...(edges.scrolls ? { role: 'region', 'aria-labelledby': captionId, tabIndex: 0 } : {})}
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

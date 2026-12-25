// What the shared table hides to each side (WEB-029). Distances are from the logical start, so both directions read the same.

export type TableEdges = {
  /** Something is out of view, so the box is a keyboard tab stop and a named region. */
  scrolls: boolean;
  before: boolean;
  after: boolean;
  /** Width of the first column while it is held in place; 0 when it moves with the rest. */
  pin: number;
  /** Room a classic scroll bar takes below and beside the rows; 0 where bars lie over the content. */
  barBlock: number;
  barInline: number;
};

export const NO_EDGES: TableEdges = { scrolls: false, before: false, after: false, pin: 0, barBlock: 0, barInline: 0 };

type Box = Pick<HTMLElement, 'scrollLeft' | 'scrollWidth' | 'clientWidth' | 'scrollHeight' | 'clientHeight' | 'offsetWidth' | 'offsetHeight'>;

export function tableEdges(box: Box, firstColumnWidth: number): TableEdges {
  // One pixel of slack: zoomed and fractional widths leave rounding behind.
  const wide = box.scrollWidth - box.clientWidth;
  const offset = Math.abs(box.scrollLeft); // negative in right to left
  const sideways = wide > 1;
  const before = sideways && offset > 1;
  const after = sideways && offset < wide - 1;
  // Held only once scrolled (at the start it is in view anyway) and only up to half of the width.
  const pin = before && firstColumnWidth <= box.clientWidth / 2 ? firstColumnWidth : 0;
  const barBlock = box.offsetHeight - box.clientHeight;
  const barInline = box.offsetWidth - box.clientWidth;
  return { scrolls: sideways || box.scrollHeight - box.clientHeight > 1, before, after, pin, barBlock, barInline };
}

/** Measures now, on every scroll and whenever the box or the table changes size. Returns the way to stop. */
export function watchTable(scroller: HTMLElement, onEdges: (edges: TableEdges) => void, Observer: typeof ResizeObserver): () => void {
  const measure = () => {
    const first = scroller.querySelector('thead th');
    onEdges(tableEdges(scroller, first ? first.getBoundingClientRect().width : 0));
  };
  const observer = new Observer(measure);
  observer.observe(scroller);
  if (scroller.firstElementChild) observer.observe(scroller.firstElementChild);
  scroller.addEventListener('scroll', measure, { passive: true });
  measure();
  return () => {
    observer.disconnect();
    scroller.removeEventListener('scroll', measure);
  };
}

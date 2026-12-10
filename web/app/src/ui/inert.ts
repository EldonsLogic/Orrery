/**
 * Makes everything outside the `keep` elements inert (not focusable, hidden from assistive tech) and returns a function that
 * restores it. Used while a modal or the phone drawer is open (WCAG 2.4.3, 4.1.2). Elements that were already inert stay inert
 * after restore. The kept elements must not contain one another.
 */
export function inertOutside(...keep: HTMLElement[]): () => void {
  const path = new Set<Element>();
  for (const k of keep) {
    for (let node: Element | null = k; node && node !== document.body; node = node.parentElement) path.add(node);
  }
  const changed: HTMLElement[] = [];
  for (const node of path) {
    for (const sibling of Array.from(node.parentElement?.children ?? [])) {
      if (path.has(sibling) || !(sibling instanceof HTMLElement) || sibling.inert || sibling.tagName === 'SCRIPT') continue;
      sibling.inert = true;
      changed.push(sibling);
    }
  }
  return () => changed.forEach((el) => { el.inert = false; });
}

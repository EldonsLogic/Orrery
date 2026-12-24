/**
 * Words a person would not say: `visit_log`, `4e5f607182930415`. For tests: what a page shows in text and in names for a screen reader.
 * A part under `data-code` is left out: there the page gives a name first, and the code for a person who has to look it up.
 */
const MACHINE = /[A-Za-z0-9]+(?:_[A-Za-z0-9]+)+|\b(?=[0-9a-f]*[0-9])(?=[0-9a-f]*[a-f])[0-9a-f]{8,}\b/g;

export function machineWords(root: Element): string[] {
  const found = new Set<string>();
  const read = (text: string | null) => text?.match(MACHINE)?.forEach((word) => found.add(word));
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, (node) =>
    node instanceof Element && node.matches('[data-code], script, style') ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT);
  for (let node = walk.nextNode(); node; node = walk.nextNode()) read(node instanceof Element ? node.getAttribute('aria-label') : node.textContent);
  return [...found];
}

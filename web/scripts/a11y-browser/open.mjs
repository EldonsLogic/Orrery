// QA-014: findings left open, each with where it is being handled. A finding that is not listed here fails the pass.
export const OPEN = [
  // EmailBuilder.module.css is being changed by #1039: the preview line of a block row is cut off at 320px.
  { address: /\/marketing\/email\/[^/]+\/$/, finding: /reflow: cut off: span\.\w*rowDetail/ },
  // Both demo pages' files are being changed by #1068. The sticky "why" box covers a focused row button at 400 % zoom:
  { address: /\/files\/ \(demo build\)$/, finding: /focus obscured: button\./ },
  // The example invoice keeps its paper width and scrolls sideways in its own focusable region (WCAG 1.4.10, layout
  // that needs two dimensions); a person decides whether that stands.
  { address: /\/documents\/ \(demo build\)$/, finding: /reflow: scrolls sideways: div\.\w*paper / },
];

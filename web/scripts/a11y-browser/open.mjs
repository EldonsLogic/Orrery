// QA-014: findings left open, each with where it is being handled. A finding that is not listed here fails the pass.
export const OPEN = [
  // EmailBuilder.module.css is being changed by #1039: the preview line of a block row is cut off at 320px.
  { address: /\/marketing\/email\/[^/]+\/$/, finding: /reflow: cut off: span\.\w*rowDetail/ },
];

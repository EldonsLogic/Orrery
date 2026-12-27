// QA-014: findings left open, each with where it is being handled. A finding that is not listed here fails the pass.
export const OPEN = [
  // The preview line of a block row is cut off at 320px, also after #1039. Nobody has it yet.
  { address: /\/marketing\/email\/[^/]+\/$/, finding: /reflow: cut off: span\.\w*rowDetail/ },
];

// Pages that are NOT checked: they need the demo's server, which this pass does not have. Each must still show its error
// screen; once it shows anything else the entry is red.
export const NOT_CHECKED = [
  { address: /^app (en|ar) \/(demo|approval\/try|approvals|notifications|practice|records)\/ \(demo build\)$/, why: 'the demo server is not there, so only its "did not load" screen shows' },
];

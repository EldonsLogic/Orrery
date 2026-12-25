// QA-014: findings left open, each with where it is being handled. A finding that is not listed here fails the pass.
export const OPEN = [
  // EmailBuilder.module.css is being changed by #1039: the preview line of a block row is cut off at 320px.
  { address: /\/marketing\/email\/monthly_offer\/$/, finding: /reflow: cut off: span\.\w*rowDetail/ },
  // The exported /404/ page is the framework's own, English only and without lang; a site-wide 404 page needs a
  // decision (an experimental Next setting, or a page under each language).
  { address: /^marketing en \/404\/$/, finding: /(language: |html-has-lang|skip link)/ },
];

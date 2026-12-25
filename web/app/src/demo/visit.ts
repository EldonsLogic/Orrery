// What this browser keeps of a visit to the online judge demo besides the session cookie (WEB-062, ADR-0141). The records a
// visitor typed are each tab's own (records/planData.ts).

/** The digest of the plan whose building steps were already played on the page of the practice company (practice/reveal.ts). */
export const SEEN = 'seshna.practice.seen';

/** Tells the other open tabs of this browser that a visit ended or another one began. It holds no word of the visit and is gone again at once. */
export const LEFT = 'seshna.demo.left';
export function tellOtherTabs(): void {
  try {
    localStorage.setItem(LEFT, '1');
    localStorage.removeItem(LEFT);
  } catch { /* a browser that keeps nothing keeps no session either */ }
}

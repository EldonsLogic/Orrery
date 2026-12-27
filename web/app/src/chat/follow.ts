// Chat auto-scroll (WEB-029): follow a streaming answer only while the reader is at the end of the page, so scrolling
// up to read an earlier turn is never undone by each new word (WCAG 2.2 SC 2.2.2). Pure.
export const FOLLOW_SLACK_PX = 120;
export const followsStream = (v: { innerHeight: number; scrollY: number; scrollHeight: number }): boolean =>
  v.innerHeight + v.scrollY >= v.scrollHeight - FOLLOW_SLACK_PX;

/** Where the page goes when the conversation grows: to its end, so the newest turn sits just above the message box, but
    never past the first line of the reply (`replyTop`, its place on the page), so a long one is read from its start. Where
    `give` more pixels reach the end, it goes there: only the name above that line leaves the screen. Null
    when the reader is further down already: the page only ever moves on. */
export function landing(v: { innerHeight: number; scrollY: number; scrollHeight: number; replyTop?: number; give?: number }): number | null {
  const end = Math.max(0, v.scrollHeight - v.innerHeight);
  const first = v.replyTop ?? Infinity;
  const top = end <= first + (v.give ?? 0) ? end : first;
  return top >= v.scrollY ? top : null;
}

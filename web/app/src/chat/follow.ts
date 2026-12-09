// Chat auto-scroll (WEB-029): follow a streaming answer only while the reader is at the end of the page, so scrolling
// up to read an earlier turn is never undone by each new word (WCAG 2.2 SC 2.2.2). Pure.
export const FOLLOW_SLACK_PX = 120;
export const followsStream = (v: { innerHeight: number; scrollY: number; scrollHeight: number }): boolean =>
  v.innerHeight + v.scrollY >= v.scrollHeight - FOLLOW_SLACK_PX;

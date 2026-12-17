// Pure rules for the hero slider, kept apart from React so they can be tested.
export const SLIDE_COUNT = 3;
/** Time each slide stays before the slider moves on. */
export const AUTOPLAY_MS = 6000;
/** A swipe must be at least this many pixels and mostly horizontal. */
const SWIPE_MIN = 48;

export const nextIndex = (index: number, step: number, count = SLIDE_COUNT) => (((index + step) % count) + count) % count;

/**
 * Autoplay runs only when nothing holds it. `paused` is sticky (the Pause button, arrows, dots, swipes, keys) and only Play
 * clears it; `held` is the pointer or keyboard focus resting inside the hero and lifts when it leaves.
 */
export const autoplayRunning = (s: { paused: boolean; held: boolean; reduced: boolean; hidden: boolean; onScreen: boolean }) =>
  !s.paused && !s.held && !s.reduced && !s.hidden && s.onScreen;

/** Arrow keys follow reading direction: in Arabic the next slide is on the left. */
export function stepForKey(key: string, rtl: boolean): -1 | 0 | 1 {
  if (key === 'ArrowRight') return rtl ? -1 : 1;
  if (key === 'ArrowLeft') return rtl ? 1 : -1;
  return 0;
}

/** Swiping toward the reading direction's end goes to the next slide. */
export function swipeStep(dx: number, dy: number, rtl: boolean): -1 | 0 | 1 {
  if (Math.abs(dx) < SWIPE_MIN || Math.abs(dx) < Math.abs(dy) * 1.3) return 0;
  return (dx < 0) !== rtl ? 1 : -1;
}

import { useCallback, useEffect, useState } from 'react';
import { SEEN } from '../../demo/visit';

const WHOLE_MS = 3200;

/** True once per plan and browser; false too when motion is reduced or nothing can be remembered. */
function firstVisit(plan: string): boolean {
  try {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return false;
    return window.localStorage.getItem(SEEN) !== plan;
  } catch {
    return false;
  }
}

/**
 * How many of `total` items to show: all of them, except on the first visit, when they appear one after another within
 * a few seconds. A reload shows the finished list, also one in the middle of the reveal.
 */
export function useReveal(total: number, plan: string) {
  const [shown, setShown] = useState(() => (firstVisit(plan) ? 0 : total));
  const running = shown < total;
  useEffect(() => {
    if (!running) return;
    try {
      window.localStorage.setItem(SEEN, plan);
    } catch {
      /* it plays again next time */
    }
    const timer = window.setInterval(() => setShown((n) => n + 1), Math.min(400, WHOLE_MS / total));
    return () => window.clearInterval(timer);
  }, [running, total, plan]);
  return { shown, running, finish: useCallback(() => setShown(total), [total]) };
}

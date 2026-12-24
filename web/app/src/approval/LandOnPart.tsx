'use client';

import { useEffect } from 'react';

/** The plan is loaded after the page has opened, so a link to one of its parts (`/approval/#oa-kind-approval`) found nothing and
 * stayed at the top (WEB-062). This goes there, with the focus, as soon as the part is on the page; not once the visitor has moved. */
export function LandOnPart() {
  useEffect(() => {
    const id = window.location.hash.slice(1);
    if (!id) return;
    const moved = ['wheel', 'touchstart', 'pointerdown', 'keydown'] as const;
    const stop = () => {
      seen.disconnect();
      moved.forEach((e) => window.removeEventListener(e, stop));
    };
    const land = () => {
      const part = document.getElementById(id);
      if (!part) return;
      stop();
      part.scrollIntoView({ block: 'start' });
      part.focus({ preventScroll: true });
    };
    const seen = new MutationObserver(land);
    seen.observe(document.body, { childList: true, subtree: true });
    moved.forEach((e) => window.addEventListener(e, stop));
    land();
    return stop;
  }, []);
  return null;
}

// QA-014: the functions that run inside the page. Injected as source (`install`), so they use nothing from Node.
export function install() {
  const SELECTOR = 'a[href], area[href], button, input:not([type="hidden"]), select, textarea, summary, iframe:not([sandbox=""]), [tabindex], [contenteditable="true"]';
  const shown = (el) => el.checkVisibility({ visibilityProperty: true });
  const describe = (el) => {
    if (!el) return 'nothing';
    const name = (el.getAttribute('aria-label') || el.innerText || el.labels?.[0]?.innerText || el.getAttribute('name') || '').replace(/\s+/g, ' ').trim().slice(0, 40);
    const cls = typeof el.className === 'string' && el.className ? `.${el.className.split(' ')[0].replace(/__[\w-]{5,}$/, '')}` : '';
    return `${el.tagName.toLowerCase()}${el.id && !/^[«:_]/.test(el.id) ? `#${el.id}` : ''}${cls}${name ? ` "${name}"` : ''}`;
  };
  const tabbables = () =>
    [...document.querySelectorAll(SELECTOR)].filter(
      (el) => el.tabIndex >= 0 && !el.matches(':disabled') && !el.closest('[inert]') && shown(el) &&
        // one stop for each radio group: the checked one, else the first
        (el.type !== 'radio' || el === (document.querySelector(`input[type="radio"][name="${CSS.escape(el.name)}"]:checked`) ?? document.querySelector(`input[type="radio"][name="${CSS.escape(el.name)}"]`))),
    );
  const look = (el) => {
    if (!el) return '';
    return ['', '::after', '::before'].map((pseudo) => {
      const s = getComputedStyle(el, pseudo || null);
      return [s.outlineStyle === 'none' ? '' : `${s.outlineStyle} ${s.outlineWidth} ${s.outlineColor}`, s.boxShadow, s.borderColor, s.borderWidth, s.backgroundColor, s.textDecorationLine, s.transform, s.opacity, s.clipPath].join('|');
    }).join('#');
  };
  const looks = (el) => [el, el.parentElement, el.nextElementSibling, el.labels?.[0]].map(look);
  const before = new Map();
  // Nothing takes focus after this place, apart from what stands inside it.
  const atEnd = (from) => !tabbables().some((other) => from.compareDocumentPosition(other) & Node.DOCUMENT_POSITION_FOLLOWING && !from.contains(other));
  let driven = null;
  let leaves = false;
  // What counts is the settled look, so nothing may still be moving when it is measured.
  const still = document.createElement('style');
  still.textContent = '*, *::before, *::after { transition: none !important; animation: none !important; scroll-behavior: auto !important; }';
  document.head.append(still);

  return {
    describe,
    /** Call with nothing focused: remembers how every control looks, so that focus can be told apart. */
    remember() {
      document.activeElement?.blur();
      // A frame that runs nothing holds nothing to operate. Tab is kept out of it: Chrome draws such a frame in its own
      // process, where the next Tab can get lost and end the walk early.
      for (const frame of document.querySelectorAll('iframe[sandbox=""]')) frame.tabIndex = -1;
      before.clear();
      for (const el of tabbables()) before.set(el, looks(el));
      return { tabbable: before.size, positive: [...document.querySelectorAll('[tabindex]')].filter((el) => el.tabIndex > 0).map(describe) };
    },
    /** Two frames, so that scroll handlers (a button that appears on scroll) have run before the next Tab. */
    frames: () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
    /** The focused element after one Tab. */
    stop() {
      const el = document.activeElement;
      if (!el || el === document.body || el === document.documentElement) return { end: true };
      // A native date or time field has a stop for each of its parts: the same element again is not a trap.
      if (el === window.qa014prev && el.matches('input[type="date"], input[type="time"], input[type="datetime-local"], input[type="month"], input[type="week"]')) return { within: true, who: describe(el) };
      const again = el.hasAttribute('data-qa014-seen');
      // Tab may wrap from the last control to the first one; a return to any other control is a trap.
      const wrapped = again && el.hasAttribute('data-qa014-first');
      if (!document.querySelector('[data-qa014-first]')) el.setAttribute('data-qa014-first', '');
      el.setAttribute('data-qa014-seen', '');
      // A visually hidden radio or checkbox is drawn by its label: judge that.
      const own = el.getBoundingClientRect();
      const stand = own.width < 2 || own.height < 2 ? [...(el.labels ?? []), el.parentElement].find((n) => n.getBoundingClientRect().width > 2) : null;
      const r = stand?.getBoundingClientRect() ?? own;
      // The part of it that is on the screen: hidden means every sampled point of that part is covered (2.4.11).
      const left = Math.max(r.left, 0);
      const top = Math.max(r.top, 0);
      const wide = Math.min(r.right, document.documentElement.clientWidth) - left;
      const high = Math.min(r.bottom, innerHeight) - top;
      const points = [[0.5, 0.5], [0.1, 0.5], [0.9, 0.5], [0.5, 0.1], [0.5, 0.9]];
      let cover = null;
      const hit = points.some(([x, y]) => {
        const at = document.elementFromPoint(left + wide * x, top + high * y);
        const own = at && ((stand ?? el).contains(at) || at.contains(el) || [...(el.labels ?? [])].some((l) => l.contains(at)));
        if (!own) cover = at;
        return own;
      });
      const known = before.get(el);
      const prev = window.qa014prev;
      window.qa014prev = el;
      return {
        again,
        wrapped,
        who: describe(el),
        hidden: r.width < 2 || r.height < 2 || r.right <= 0 || r.left >= document.documentElement.clientWidth || r.bottom <= 0 || r.top >= innerHeight,
        obscured: !hit,
        cover: hit ? '' : describe(cover),
        noRing: known ? looks(el).every((now, i) => now === known[i]) : false,
        backwards: !again && prev?.isConnected ? Boolean(el.compareDocumentPosition(prev) & Node.DOCUMENT_POSITION_FOLLOWING) : false,
      };
    },
    /** True when controls sit in a header or a navigation before the content, so that a way past them is needed (2.4.1). */
    repeatedBlock() {
      return tabbables().some((el) => el.closest('header, nav') && !el.closest('main'));
    },
    /** What screen this is: is there a main area with text, and is it the not-found or the error screen. */
    screen() {
      const main = document.querySelector('main');
      const marked = [...document.querySelectorAll('[data-page-state]')].map((el) => el.dataset.pageState);
      // The app's loading mark and its skeletons count as loading without a mark of their own.
      // Inside [data-specimen] (the component preview) a spinner is what the page shows, not a sign that it is loading.
      if ([...(main?.querySelectorAll('[data-loading="true"], [aria-busy="true"]') ?? [])].some((el) => !el.closest('[data-specimen]'))) marked.push('loading');
      return {
        main: Boolean(main),
        text: main?.innerText.trim().length ?? 0,
        screen: ['error', 'signed-out', 'not-found', 'loading'].find((state) => marked.includes(state)) ?? null,
        path: location.pathname,
      };
    },
    /** True when something in the main area takes focus. */
    mainHasControls: () => tabbables().some((el) => el.closest('#main')),
    /** Controls Tab never reached, and things that act on a click but take no focus. */
    missed() {
      const unreached = tabbables().filter((el) => !el.hasAttribute('data-qa014-seen')).map(describe);
      const mouseOnly = [...document.querySelectorAll('body *')].filter((el) => {
        const props = el[Object.keys(el).find((k) => k.startsWith('__reactProps')) ?? ''];
        if (!props?.onClick && !el.onclick) return false;
        if (el.closest('a[href], button, label, summary, input, select, textarea, [tabindex]')) return false;
        // a wrapper that only listens for its own controls, or a backdrop whose dialog has Escape, is not a control
        return shown(el) && !el.querySelector(SELECTOR) && getComputedStyle(el).cursor === 'pointer';
      }).map(describe);
      return { unreached, mouseOnly };
    },
    /** Loss at this width: the page scrolls sideways, content is cut off, or something other than a table scrolls sideways. */
    reflow() {
      const width = document.documentElement.clientWidth;
      const found = new Set();
      const page = document.documentElement.scrollWidth - width;
      for (const el of document.querySelectorAll('body *')) {
        if (!shown(el) || el.closest('[aria-hidden="true"], [inert], svg, select')) continue;
        const r = el.getBoundingClientRect();
        if (r.width <= 2 || r.height <= 2) continue; // visually hidden text
        const s = getComputedStyle(el);
        const hasText = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
        const scrollsSideways = /auto|scroll/.test(s.overflowX) && el.scrollWidth > el.clientWidth + 1;
        const table = el.matches('table, pre') || el.querySelector('table, pre') || el.closest('table, pre');
        if (scrollsSideways && !table && !el.matches('input, textarea')) found.add(`scrolls sideways: ${describe(el)}`);
        if (hasText && /hidden|clip/.test(s.overflowX + s.overflowY) && (el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 2)) found.add(`cut off: ${describe(el)}`);
        if (!hasText && !el.matches('input, select, textarea, button, img')) continue;
        for (let up = el.parentElement; ; up = up.parentElement) {
          if (!up || up === document.body || up === document.documentElement) {
            if (r.right > width + 1 || r.left < -1) {
              if (page > 1 || s.position === 'fixed') found.add(`outside the screen: ${describe(el)}`);
              else if (r.right > 1 && r.left < width - 1) found.add(`cut off at the screen edge: ${describe(el)}`);
            }
            break;
          }
          const ox = getComputedStyle(up).overflowX;
          if (/auto|scroll/.test(ox)) break;
          if (/hidden|clip/.test(ox)) {
            const box = up.getBoundingClientRect();
            // wholly outside: parked off screen (a carousel slide, a closed menu); partly outside: cut off
            if (box.width > 2 && r.right > box.left && r.left < box.right && (r.right > box.right + 1 || r.left < box.left - 1)) found.add(`cut off by its box: ${describe(el)}`);
            break;
          }
        }
      }
      if (page > 1) found.add(`the page scrolls sideways by ${page} px`);
      return [...found];
    },
    /** Buttons that open something: each gets a number so the runner can drive them one by one. */
    openers() {
      // Read when the page's own handlers have run and before the browser moves the focus: a menu may have closed and given
      // the focus back to its button by then. A handler that takes the Tab for itself never makes it leave the page.
      window.addEventListener('keydown', (e) => {
        if (e.key !== 'Tab') return;
        const from = [document.activeElement, e.target].find((el) => el?.isConnected && !el.contains(document.body)) ?? driven;
        leaves = !e.defaultPrevented && atEnd(from);
      });
      return tabbables().filter((el) => el.hasAttribute('aria-expanded') || el.hasAttribute('aria-haspopup')).map((el, i) => {
        el.dataset.qa014opener = i;
        return describe(el);
      });
    },
    opener(i, focus) {
      const el = document.querySelector(`[data-qa014opener="${i}"]`);
      if (!el) return { gone: true };
      if (focus) {
        el.focus();
        driven = el;
        leaves = false;
      }
      return { popup: el.hasAttribute('aria-haspopup'), expanded: el.getAttribute('aria-expanded'), focused: document.activeElement === el, lost: !document.activeElement || document.activeElement === document.body, leaves, now: describe(document.activeElement), dialog: Boolean([...document.querySelectorAll('[role="dialog"]')].some(shown)) };
    },
  };
}

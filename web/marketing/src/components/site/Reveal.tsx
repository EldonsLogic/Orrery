'use client';

import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react';

// Fade and rise on enter. The server render is fully visible (no JS, no flash for crawlers); once mounted, elements
// below the fold are armed and revealed by an IntersectionObserver. `data-inview` also flips back to false off-screen,
// so CSS can pause ambient animations (see .s-pause-offscreen). Reduced motion: never armed, nothing moves.
type State = 'static' | 'armed' | 'shown';

export function Reveal({ children, delay = 0, className, as: Tag = 'div' }: {
  children: ReactNode;
  /** Stagger in milliseconds. */
  delay?: number;
  className?: string;
  as?: 'div' | 'section' | 'article' | 'li' | 'p';
}) {
  const ref = useRef<HTMLElement | null>(null);
  const [state, setState] = useState<State>('static');
  const [inView, setInView] = useState(true);

  useEffect(() => {
    const el = ref.current;
    if (!el || typeof IntersectionObserver === 'undefined') return;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    // Already on screen at load: leave it visible instead of flashing it out and back in.
    if (el.getBoundingClientRect().top >= window.innerHeight) setState('armed');
    const io = new IntersectionObserver(
      ([entry]) => {
        setInView(entry.isIntersecting);
        if (entry.isIntersecting) setState('shown');
      },
      { rootMargin: '0px 0px -8% 0px' },
    );
    io.observe(el);
    return () => io.disconnect();
  }, []);

  const style = delay ? ({ '--s-delay': `${delay}ms` } as CSSProperties) : undefined;
  return (
    <Tag
      ref={ref as never}
      className={className ? `s-reveal ${className}` : 's-reveal'}
      data-reveal={state}
      data-inview={inView}
      style={style}
    >
      {children}
    </Tag>
  );
}

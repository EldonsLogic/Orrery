'use client';

import { useEffect, useRef, useState } from 'react';
import { build, pointAt, type ArtKind } from './dotArtShapes';
import { useHome } from './HomeContext';
import { useThemeTick } from './hooks';
import { loadMark } from './markPath';

/**
 * Decorative dot drawing behind a hero slide. Only the active slide animates; motion stops with the page's pause
 * control, offscreen, in hidden tabs and under reduced motion. Position and size come from --art-* on the slide.
 */
export function DotArt({ kind, active }: { kind: ArtKind; active: boolean }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const [ready, setReady] = useState(false);
  const { paused, locale } = useHome();
  const theme = useThemeTick();

  useEffect(() => {
    const canvas = ref.current, host = canvas?.parentElement;
    const ctx = canvas?.getContext('2d');
    if (!canvas || !host || !ctx) return;
    const reduced = matchMedia('(prefers-reduced-motion: reduce)');
    let disposed = false, visible = true, frame = 0, color = '', w = 1, h = 1, ratio = 1, mark: Path2D | null = null;
    let art: ReturnType<typeof build> = { dots: [], flows: [] };

    const paint = (time: number, live: boolean) => {
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      ctx.clearRect(0, 0, w, h);
      ctx.fillStyle = color;
      for (const d of art.dots) {
        ctx.globalAlpha = Math.min(1, d.a * 1.35) * (live ? 0.55 + 0.45 * (0.5 + 0.5 * Math.sin(time * 0.0016 - d.phase)) : 0.8);
        const r = d.r * 1.15;
        ctx.fillRect(d.x - r, d.y - r, r * 2, r * 2);
      }
      const t = live ? time / 1000 : 0;
      for (const f of art.flows) for (let j = 0; j < f.count; j++) for (let k = 0; k < 6; k++) {
        const at = (((t * f.speed + f.offset + j / f.count - k * 0.012) % 1) + 1) % 1;
        const [x, y] = pointAt(f.pts, at);
        ctx.globalAlpha = (1 - k / 6) * 0.95;
        const r = k ? 1.3 : 2.1;
        ctx.fillRect(x - r, y - r, r * 2, r * 2);
      }
      ctx.globalAlpha = 1;
    };
    const live = () => active && visible && !paused && !document.hidden && !reduced.matches;
    const loop = (time: number) => { paint(time, true); frame = live() ? requestAnimationFrame(loop) : 0; };
    const sync = () => { cancelAnimationFrame(frame); frame = 0; paint(performance.now(), false); if (live()) frame = requestAnimationFrame(loop); };
    const layout = () => {
      const box = host.getBoundingClientRect(); w = box.width; h = box.height;
      ratio = Math.min(devicePixelRatio || 1, 2);
      canvas.width = Math.round(w * ratio); canvas.height = Math.round(h * ratio);
      const css = getComputedStyle(host);
      color = css.getPropertyValue('--color-primary').trim();
      // --art-x is measured from the inline start of the card, so the drawing mirrors in right-to-left.
      const ax = (parseFloat(css.getPropertyValue('--art-x')) || 50) / 100;
      const cx = w * (css.direction === 'rtl' ? 1 - ax : ax);
      const cy = (h * (parseFloat(css.getPropertyValue('--art-y')) || 50)) / 100;
      const s = (w * (parseFloat(css.getPropertyValue('--art-size')) || 50)) / 100;
      art = build(kind, w, h, cx, cy, Math.min(s, h * (kind === 'mark' ? 1.3 : 0.86)), mark, ctx);
      sync();
    };
    const observer = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; sync(); });
    const sizing = new ResizeObserver(layout);
    observer.observe(host); sizing.observe(host);
    document.addEventListener('visibilitychange', sync); reduced.addEventListener('change', sync);
    const start = (ok: boolean) => { if (!disposed) requestAnimationFrame(() => { if (!disposed) { layout(); setReady(ok); } }); };
    if (kind === 'mark') loadMark().then((d) => { mark = new Path2D(d); start(true); }).catch(() => start(false)); else start(true);
    return () => { disposed = true; cancelAnimationFrame(frame); observer.disconnect(); sizing.disconnect(); document.removeEventListener('visibilitychange', sync); reduced.removeEventListener('change', sync); };
  }, [kind, active, theme, locale, paused]);

  return <canvas ref={ref} className="h-dot-art" data-ready={ready} aria-hidden="true" />;
}

import { useEffect, useRef, useState } from 'react';
import { usePreferences } from './preferences';
import { Mark } from './Mark';

type Particle = { homeX: number; homeY: number; x: number; y: number; inside: boolean; phase: number };
let markPromise: Promise<string> | undefined;

/** Read the supplied, unmodified small-size logo once; no hand-reconstructed geometry. */
function loadMark(): Promise<string> {
  return markPromise ??= fetch('/brand/seshna-mark-small.svg').then(response => {
    if (!response.ok) throw new Error('Brand asset unavailable');
    return response.text();
  }).then(svg => {
    const path = new DOMParser().parseFromString(svg, 'image/svg+xml').querySelector('path')?.getAttribute('d');
    if (!path) throw new Error('Brand path unavailable');
    return path;
  }).catch(error => { markPromise = undefined; throw error; });
}

/**
 * Decorative Nuqta S field. Frame-independent easing, bounded density and cached
 * geometry keep React out of the animation loop. Orientation is never altered.
 */
export function HeroField({ active = true }: { active?: boolean }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [ready, setReady] = useState(false);
  const theme = usePreferences(s => s.theme);
  const paused = usePreferences(s => s.motionPaused);

  useEffect(() => {
    const canvas = canvasRef.current;
    const host = canvas?.parentElement;
    if (!canvas || !host) return;
    const ctx = canvas.getContext('2d', { alpha: true });
    if (!ctx) return;
    const interactionHost = host.parentElement ?? host;
    const reduced = matchMedia('(prefers-reduced-motion: reduce)');
    const coarse = matchMedia('(pointer: coarse)');
    let disposed = false, visible = true, frame = 0, previous = 0;
    let width = 1, height = 1, ratio = 1, color = '', path: Path2D | null = null;
    let bounds = host.getBoundingClientRect();
    let particles: Particle[] = [];
    const pointer = { x: -1000, y: -1000, targetX: -1000, targetY: -1000, active: false };

    const paint = (time: number, animate: boolean) => {
      if (!path || disposed) return;
      const dt = Math.min(.05, (time - (previous || time - 16)) / 1000);
      previous = time;
      const ease = 1 - Math.exp(-9 * dt);
      pointer.x += (pointer.targetX - pointer.x) * ease;
      pointer.y += (pointer.targetY - pointer.y) * ease;
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      ctx.clearRect(0, 0, width, height);
      ctx.fillStyle = color;
      for (const p of particles) {
        const dx = p.homeX - pointer.x, dy = p.homeY - pointer.y;
        const distance = Math.hypot(dx, dy);
        const proximity = animate && pointer.active ? Math.max(0, 1 - distance / 170) : 0;
        const strength = proximity * proximity * 28;
        const drift = animate ? Math.sin(time * .00035 + p.phase) * 2.6 : 0;
        const wantedX = p.homeX + (distance ? dx / distance * strength : 0) + drift;
        const wantedY = p.homeY + (distance ? dy / distance * strength : 0) + (animate ? Math.cos(time * .00028 + p.phase) * 2.3 : 0);
        p.x += (wantedX - p.x) * (animate ? ease : 1);
        p.y += (wantedY - p.y) * (animate ? ease : 1);
        const size = (p.inside ? 12 : 6) * (1 + proximity * .45);
        // Keep the headline's center quiet while retaining a legible larger mark.
        const textZone = p.homeX > width * .17 && p.homeX < width * .82 && p.homeY > height * .19 && p.homeY < height * .72;
        ctx.globalAlpha = ((p.inside ? .23 : .065) + proximity * .25) * (textZone ? .34 : 1);
        ctx.save();
        ctx.translate(p.x - size / 2, p.y - size / 2);
        ctx.scale(size / 256, size / 256);
        ctx.fill(path);
        ctx.restore();
      }
      ctx.globalAlpha = 1;
    };

    const canAnimate = () => active && visible && !document.hidden && !paused && !reduced.matches;
    const loop = (time: number) => { paint(time, true); if (canAnimate()) frame = requestAnimationFrame(loop); else frame = 0; };
    const sync = () => {
      cancelAnimationFrame(frame); frame = 0; previous = 0;
      paint(performance.now(), false);
      if (path && canAnimate()) frame = requestAnimationFrame(loop);
    };
    const resize = () => {
      bounds = host.getBoundingClientRect(); width = bounds.width; height = bounds.height;
      ratio = Math.min(devicePixelRatio || 1, 1.5);
      canvas.width = Math.round(width * ratio); canvas.height = Math.round(height * ratio);
      color = getComputedStyle(host).getPropertyValue('--brand').trim();
      if (!path) return;
      const size = Math.min(width < 700 ? width * 1.5 : width * .65, height * 1.1);
      const centerX = width < 700 ? width * .55 : width * .69;
      const originX = centerX - size / 2, originY = height * .48 - size / 2;
      const spacing = width < 700 ? 37 : 32;
      particles = [];
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      for (let y = 16; y < height; y += spacing) for (let x = 16; x < width; x += spacing) {
        const inside = ctx.isPointInPath(path, (x - originX) / size * 256, (y - originY) / size * 256);
        particles.push({ homeX: x, homeY: y, x, y, inside, phase: x * .012 + y * .02 });
      }
      sync();
    };
    const move = (event: PointerEvent) => {
      if (coarse.matches || reduced.matches || paused) return;
      pointer.active = true; pointer.targetX = event.clientX - bounds.left; pointer.targetY = event.clientY - bounds.top;
      if (pointer.x < -900) { pointer.x = pointer.targetX; pointer.y = pointer.targetY; }
    };
    const leave = () => { pointer.active = false; };
    const refreshBounds = () => { bounds = host.getBoundingClientRect(); };
    const observer = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; sync(); }, { threshold: .01 });
    const sizing = new ResizeObserver(resize);
    observer.observe(host); sizing.observe(host);
    interactionHost.addEventListener('pointermove', move); interactionHost.addEventListener('pointerleave', leave);
    window.addEventListener('scroll', refreshBounds, { passive: true });
    document.addEventListener('visibilitychange', sync); reduced.addEventListener('change', sync);
    loadMark().then(d => { if (disposed) return; path = new Path2D(d); resize(); setReady(true); }).catch(() => { if (!disposed) setReady(false); });
    return () => {
      disposed = true; cancelAnimationFrame(frame); observer.disconnect(); sizing.disconnect();
      interactionHost.removeEventListener('pointermove', move); interactionHost.removeEventListener('pointerleave', leave);
      window.removeEventListener('scroll', refreshBounds); document.removeEventListener('visibilitychange', sync); reduced.removeEventListener('change', sync);
    };
  }, [theme, paused, active]);

  return <div className="hero-field" aria-hidden="true"><canvas ref={canvasRef} data-ready={ready}/>{!ready && <Mark className="hero-field-fallback" size={550}/>}</div>;
}

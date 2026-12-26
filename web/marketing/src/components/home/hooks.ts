'use client';

import { useEffect, useRef, useState, type RefObject } from 'react';
import { useHome } from './HomeContext';

export const reducedMotion = () => typeof matchMedia !== 'undefined' && matchMedia('(prefers-reduced-motion: reduce)').matches;

/** True while the element is on screen. */
export function useOnScreen(ref: RefObject<HTMLElement | null>, margin = '0px') {
  const [on, setOn] = useState(false);
  useEffect(() => {
    if (!ref.current) return;
    const observer = new IntersectionObserver(([entry]) => setOn(entry.isIntersecting), { rootMargin: margin });
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [ref, margin]);
  return on;
}

/** Advances a counter every `ms` while the visual is on screen and motion is allowed; with `once` it stops at the last step. */
export function useLoop(ref: RefObject<HTMLElement | null>, ms: number, length: number, once = false) {
  const { paused } = useHome();
  const on = useOnScreen(ref);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!on || paused || reducedMotion()) return;
    const timer = window.setInterval(() => setTick((v) => (once ? Math.min(v + 1, length - 1) : (v + 1) % length)), ms);
    return () => clearInterval(timer);
  }, [on, paused, ms, length, once]);
  return { tick, running: on && !paused };
}

/**
 * Plays once when the observed block first enters view and reports when the stream has finished.
 * Server render and reduced motion: phase "static", the text is simply there ("gen-done"). After mount the block is
 * armed ("js-gen" hides the words) and reveals on entering view; blocks already on screen reveal at once.
 */
export function useGenerate<T extends HTMLElement>(durationMs: number) {
  const ref = useRef<T>(null);
  const [phase, setPhase] = useState<'static' | 'armed' | 'revealed' | 'done'>('static');
  useEffect(() => {
    const el = ref.current;
    if (!el || reducedMotion()) return;
    const onScreen = () => { const r = el.getBoundingClientRect(); return r.top < innerHeight * 0.88 && r.bottom > 0; };
    if (onScreen()) { setPhase('revealed'); return; }
    setPhase('armed');
    const observer = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return;
      observer.disconnect();
      setPhase('revealed');
    }, { threshold: 0, rootMargin: '0px 0px -12% 0px' });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    if (phase !== 'revealed') return;
    const timer = window.setTimeout(() => setPhase('done'), Math.min(durationMs, 3200));
    return () => clearTimeout(timer);
  }, [phase, durationMs]);
  const className = { static: 'gen-done', armed: 'js-gen', revealed: 'js-gen revealed', done: 'js-gen revealed gen-done' }[phase];
  return { ref, className, revealed: phase === 'revealed' || phase === 'done' };
}

/** Types `text` char by char; returns what is shown so far. Static (full text) until `play` flips on. */
export function useTyped(text: string, play: boolean, startMs = 200, stepMs = 32) {
  const [typed, setTyped] = useState(text);
  useEffect(() => {
    if (!play || reducedMotion()) { setTyped(text); return; }
    const chars = Array.from(text);
    const timers = chars.map((_, i) => window.setTimeout(() => setTyped(chars.slice(0, i + 1).join('')), startMs + i * stepMs));
    setTyped('');
    return () => timers.forEach(clearTimeout);
  }, [text, play, startMs, stepMs]);
  return typed;
}

/** Bumps when the page theme changes (system scheme or a data-theme attribute), so canvases re-read their colour. */
export function useThemeTick() {
  const [tick, setTick] = useState(0);
  useEffect(() => {
    const bump = () => setTick((v) => v + 1);
    const query = matchMedia('(prefers-color-scheme: dark)');
    query.addEventListener('change', bump);
    const observer = new MutationObserver(bump);
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
    return () => { query.removeEventListener('change', bump); observer.disconnect(); };
  }, []);
  return tick;
}

/** Reduced-motion preference as state: false on the server and first render, so hydration always matches. */
export function useReduced() {
  const [reduced, setReduced] = useState(false);
  useEffect(() => setReduced(reducedMotion()), []);
  return reduced;
}

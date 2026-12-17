import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import homeAr from '../../content/home/ar.json';
import homeEn from '../../content/home/en.json';
import { AUTOPLAY_MS, autoplayRunning, nextIndex, SLIDE_COUNT, stepForKey, swipeStep } from '../components/home/heroSlider';
import { homeCopy, lookup } from '../site/home';

const src = (p: string) => readFileSync(join(__dirname, '..', p), 'utf8');
const base = { paused: false, held: false, reduced: false, hidden: false, onScreen: true };

describe('hero slider logic', () => {
  it('has three slides and advances about every six seconds', () => {
    expect(SLIDE_COUNT).toBe(3);
    expect(AUTOPLAY_MS).toBeGreaterThanOrEqual(5500);
    expect(AUTOPLAY_MS).toBeLessThanOrEqual(6500);
  });

  it('loops in both directions', () => {
    expect(nextIndex(0, 1)).toBe(1);
    expect(nextIndex(2, 1)).toBe(0);
    expect(nextIndex(0, -1)).toBe(2);
  });

  it('autoplays only when nothing holds it', () => {
    expect(autoplayRunning(base)).toBe(true);
    expect(autoplayRunning({ ...base, paused: true })).toBe(false); // sticky: Pause button, arrows, dots, swipe, keys
    expect(autoplayRunning({ ...base, held: true })).toBe(false); // pointer or focus inside; lifts on leave
    expect(autoplayRunning({ ...base, reduced: true })).toBe(false);
    expect(autoplayRunning({ ...base, hidden: true })).toBe(false);
    expect(autoplayRunning({ ...base, onScreen: false })).toBe(false);
  });

  it('maps arrow keys by reading direction, so they swap in Arabic', () => {
    expect(stepForKey('ArrowRight', false)).toBe(1);
    expect(stepForKey('ArrowLeft', false)).toBe(-1);
    expect(stepForKey('ArrowRight', true)).toBe(-1);
    expect(stepForKey('ArrowLeft', true)).toBe(1);
    expect(stepForKey('Enter', false)).toBe(0);
  });

  it('maps swipes by reading direction and ignores short or vertical moves', () => {
    expect(swipeStep(-80, 5, false)).toBe(1);
    expect(swipeStep(80, 5, false)).toBe(-1);
    expect(swipeStep(-80, 5, true)).toBe(-1);
    expect(swipeStep(80, 5, true)).toBe(1);
    expect(swipeStep(-20, 0, false)).toBe(0);
    expect(swipeStep(-80, 90, false)).toBe(0);
  });
});

describe('hero slider component', () => {
  const hero = src('components/home/Hero.tsx');

  it('uses the timer, pauses on hover, focus and touch, and skips autoplay for reduced motion and hidden tabs', () => {
    expect(hero).toContain('AUTOPLAY_MS');
    expect(hero).toContain('autoplayRunning');
    expect(hero).toContain('onPointerEnter');
    expect(hero).toContain('onPointerLeave');
    expect(hero).toContain('onBlur');
    expect(hero).toContain('onFocus');
    expect(hero).toContain('onPointerDown');
    expect(hero).toContain('reducedMotion()');
    expect(hero).toContain('visibilitychange');
  });

  it('exposes carousel semantics, named dots, arrows and a live region that follows autoplay', () => {
    expect(hero).toContain('aria-roledescription');
    expect(hero).toContain("t('ui.carousel')");
    expect(hero).toContain("t('ui.slide')");
    expect(hero).toContain("t('ui.slideOf')");
    expect(hero).toContain('aria-current');
    expect(hero).toContain("t('ui.prevSlide')");
    expect(hero).toContain("t('ui.nextSlide')");
    expect(hero).toMatch(/aria-live=\{running \? 'off' : 'polite'\}/);
    expect(hero).toContain('inert');
    expect(hero).toContain('stepForKey');
    expect(hero).toContain('swipeStep');
  });

  it('has an icon-only pause and play button with an accessible name and tooltip', () => {
    expect(hero).toContain("t(paused ? 'ui.playSlideshow' : 'ui.pauseSlideshow')");
    expect(hero).toContain('title={');
    expect(hero).not.toMatch(/ui\.(pauseMotion|resumeMotion)/);
    expect(readFileSync(join(__dirname, '../styles/home-hero.css'), 'utf8')).not.toContain('h-motion-toggle span');
    expect(homeEn.ui.pauseSlideshow).toBe('Pause slideshow');
    expect(homeEn.ui.playSlideshow).toBe('Play slideshow');
    expect(homeAr.ui.pauseSlideshow && homeAr.ui.playSlideshow).toBeTruthy();
  });

  it('has no slide counter text', () => {
    expect(hero).not.toMatch(/padStart|\/ 0\d/);
  });

  it('mirrors the arrows in Arabic', () => {
    expect(readFileSync(join(__dirname, '../styles/home-hero.css'), 'utf8')).toMatch(/\[dir='rtl'\] \.h-carousel-arrow svg/);
  });
});

describe('hero slide copy', () => {
  it('has a headline, line, request and reply for slides two and three, in both languages', () => {
    for (const l of ['en', 'ar'] as const) {
      const c = homeCopy(l);
      for (const n of [2, 3]) for (const k of ['title', 'description', 'prompt', 'result']) expect(lookup(c, `hero.s${n}.${k}`), `${l} s${n} ${k}`).toBeTruthy();
      expect(lookup(c, 'ui.slideOf')).toMatch(/\{n\}.*\{total\}|\{total\}.*\{n\}/);
    }
    expect(homeEn.hero.s2.title).toBe('Run your day from one place.');
    expect(homeEn.hero.s3.title).toBe('Seshna drafts. You decide.');
    expect(homeAr.hero.s3.result).toBeTruthy();
  });

  it('uses scoped wording only', () => {
    const text = JSON.stringify([homeEn.hero, homeAr.hero]);
    expect(text).not.toMatch(/entire business|whole business|guaranteed|nothing posts/i);
  });
});

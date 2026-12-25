// @vitest-environment jsdom
// QA-014: the approval pipeline on the home page plays once and then stands still (WCAG 2.2.2).
import { createElement } from 'react';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { TrustPipeline } from '../components/home/TrustPipeline';

vi.mock('../components/home/HomeContext', () => ({ useHome: () => ({ paused: false }), useT: () => (key: string) => key }));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const roots: Root[] = [];
// Unmounted while the fake timers and stubs are still there, or React goes on working after the test window is gone.
afterEach(() => { act(() => { for (const root of roots.splice(0)) root.unmount(); }); vi.useRealTimers(); vi.unstubAllGlobals(); document.body.innerHTML = ''; });

function mount(reduce: boolean) {
  vi.useFakeTimers();
  vi.stubGlobal('matchMedia', () => ({ matches: reduce }));
  vi.stubGlobal('IntersectionObserver', class {
    constructor(private seen: (entries: { isIntersecting: boolean }[]) => void) {}
    observe() { this.seen([{ isIntersecting: true }]); }
    disconnect() {}
  });
  const host = document.body.appendChild(document.createElement('div'));
  const root = createRoot(host);
  roots.push(root);
  act(() => { root.render(createElement(TrustPipeline)); });
  return () => host.querySelector('.h-pipeline')!.getAttribute('data-stage');
}
const wait = (ms: number) => act(() => { vi.advanceTimersByTime(ms); });

describe('trust pipeline', () => {
  it('runs to the last stage and stays there', () => {
    const stage = mount(false);
    expect(stage()).toBe('0');
    for (let i = 0; i < 4; i += 1) wait(1600);
    expect(stage()).toBe('4');
    for (let i = 0; i < 3; i += 1) wait(1600);
    expect(stage()).toBe('4');
  });
  it('does not move at all with reduced motion', () => {
    const stage = mount(true);
    expect(stage()).toBe('4');
    wait(8000);
    expect(stage()).toBe('4');
  });
});

'use client';

import { useEffect, useRef, useState, type RefObject } from 'react';
import { useTranslations } from 'next-intl';
import { Icon } from '../../ui';
import styles from './Shell.module.css';

/**
 * The online judge demo's menu holds the whole product, so it is often longer than the window and scrolls inside it (WEB-062).
 * As long as pages are below its lower edge this button says so, and brings them up. At the end it goes, and hands the keyboard
 * focus to the last page of the menu. `box` is the part that scrolls.
 */
export function MenuBelow({ box }: { box: RefObject<HTMLDivElement | null> }) {
  const t = useTranslations('shell.group');
  const [below, setBelow] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const look = () => {
      const more = el.scrollHeight - el.clientHeight - el.scrollTop > 8;
      if (!more && button.current && button.current === document.activeElement) [...el.querySelectorAll('a')].at(-1)?.focus({ preventScroll: true });
      setBelow(more);
    };
    look();
    el.addEventListener('scroll', look, { passive: true });
    const sizes = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(look); // the window, the opened drawer, the language
    sizes?.observe(el);
    for (const part of el.children) sizes?.observe(part);
    return () => {
      el.removeEventListener('scroll', look);
      sizes?.disconnect();
    };
  }, [box]);
  if (!below) return null;
  return (
    <button ref={button} type="button" className={styles.menuBelow} onClick={() => box.current?.scrollBy({ top: box.current.clientHeight * 0.8 })}>
      <Icon name="chevronDown" size="sm" />
      {t('below')}
    </button>
  );
}

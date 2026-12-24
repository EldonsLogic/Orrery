'use client';

import { useEffect, useState, type RefObject } from 'react';
import { useTranslations } from 'next-intl';
import { Icon } from '../../ui';
import styles from './Shell.module.css';

/**
 * The online judge demo's menu holds the whole product, so it is often longer than the window and scrolls inside it (WEB-062).
 * As long as pages are below its lower edge this button says so, and brings them up. `box` is the part that scrolls.
 */
export function MenuBelow({ box }: { box: RefObject<HTMLDivElement | null> }) {
  const t = useTranslations('shell.group');
  const [below, setBelow] = useState(false);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const look = () => setBelow(el.scrollHeight - el.clientHeight - el.scrollTop > 8);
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
    <button type="button" className={styles.menuBelow} onClick={() => box.current?.scrollBy({ top: box.current.clientHeight * 0.8 })}>
      <Icon name="chevronDown" size="sm" />
      {t('below')}
    </button>
  );
}

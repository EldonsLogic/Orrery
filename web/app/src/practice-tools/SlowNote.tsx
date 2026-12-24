'use client';

import { messages } from '../i18n';
import styles from './SlowNote.module.css';

/**
 * Under the loading mark. The export prerenders "Preparing…" in Arabic, and when the page's scripts do not arrive nothing ever
 * replaces it: no timer of ours runs. So the style sheet shows this note after a while, and the link reloads the page without a
 * script. Both languages are in the page, because the saved language is applied by a script too; `<html lang>` picks one.
 */
export function SlowNote() {
  return (
    <div className={styles.slow}>
      {(['ar', 'en'] as const).map((l) => (
        <p key={l} lang={l} dir={l === 'ar' ? 'rtl' : 'ltr'}>
          {messages[l].practice.slow} <a href="">{messages[l].practice.error.retry}</a>
        </p>
      ))}
    </div>
  );
}

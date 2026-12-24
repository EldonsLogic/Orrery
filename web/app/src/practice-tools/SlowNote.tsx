'use client';

import { useEffect, useState } from 'react';
import { messages } from '../i18n';
import { onlineDemo } from '../lib/live';
import styles from './SlowNote.module.css';

/**
 * For the online demo, once in the root layout. Every page is sent saying that it is being prepared, and when its scripts do
 * not arrive nothing ever replaces that: no timer of ours runs. So the style sheet shows this note after a while, and the link
 * reloads the page without a script. As soon as scripts run it is gone: from then on the page speaks for itself. Both
 * languages are sent, because the saved language is applied by a script too; `<html lang>` picks one.
 */
export function SlowNote() {
  const [started, setStarted] = useState(false);
  useEffect(() => setStarted(true), []);
  if (started || !onlineDemo()) return null;
  // The outer box is there from the start, so that a screen reader is told when the note inside it shows.
  return (
    <div role="status">
      <div className={styles.slow}>
        {(['ar', 'en'] as const).map((l) => (
          <p key={l} lang={l} dir={l === 'ar' ? 'rtl' : 'ltr'}>
            {messages[l].practice.slow} <a href="">{messages[l].practice.error.retry}</a>
          </p>
        ))}
      </div>
    </div>
  );
}

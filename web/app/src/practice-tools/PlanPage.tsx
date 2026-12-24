'use client';

import { useEffect, useRef, useState, type ReactNode } from 'react';
import { PracticeStates } from '../components/practice/PracticeStates';
import styles from '../components/practice/Practice.module.css';
import type { Loaded } from './port';
import { SlowNote } from './SlowNote';

/** A visitor whose sign-in ended goes to the sign-in page. */
export const leaveIfSignedOut = (answer: Loaded<unknown>) => {
  if (answer.kind === 'signedOut') window.location.replace('/demo/');
};

/** A page that reads one answer about the approved plan and draws it, under a heading that is there from the start. */
export function PlanPage<T>({ title, intro, read, children }: { title: string; intro: (data: T) => string; read: (signal: AbortSignal) => Promise<Loaded<T>>; children: (data: T) => ReactNode }) {
  const [answer, setAnswer] = useState<Loaded<T> | null>(null);
  const [turn, setTurn] = useState(0);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    const abort = new AbortController();
    void read(abort.signal).then((a) => {
      if (abort.signal.aborted) return;
      leaveIfSignedOut(a);
      setAnswer(a);
    });
    return () => abort.abort();
  }, [read, turn]);
  const retry = () => {
    heading.current?.focus(); // the button goes away with the message: the keyboard stays on the page's heading
    setAnswer(null);
    setTurn(turn + 1);
  };
  return (
    <div className={styles.page}>
      <header className={styles.head}>
        <h1 ref={heading} tabIndex={-1} className={styles.title}>{title}</h1>
        {answer?.kind === 'ready' ? <p className={styles.intro}>{intro(answer.data)}</p> : null}
      </header>
      {answer?.kind === 'ready' ? children(answer.data) : <PracticeStates answer={answer} retry={retry} />}
      {answer ? null : <SlowNote />}
    </div>
  );
}

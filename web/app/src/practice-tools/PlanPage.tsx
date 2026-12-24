'use client';

import { useEffect, useState, type ReactNode } from 'react';
import { PracticeStates } from '../components/practice/PracticeStates';
import styles from '../components/practice/Practice.module.css';
import type { Loaded } from './port';

/** A visitor whose sign-in ended goes to the sign-in page. */
export const leaveIfSignedOut = (answer: Loaded<unknown>) => {
  if (answer.kind === 'signedOut') window.location.replace('/demo/');
};

/** Why there is no answer, and what to do. A busy service or a used-up day reads as "try again". */
export function PlanState({ answer, retry }: { answer: Exclude<Loaded<unknown>, { kind: 'ready' }> | null; retry: () => void }) {
  const kind = answer?.kind;
  return <PracticeStates answer={!answer ? null : answer.kind === 'refused' ? { ...answer, again: false } : { kind: kind === 'signedOut' || kind === 'notApproved' ? kind : 'error' }} retry={retry} />;
}

/** A page that reads one answer about the approved plan and draws it, under a heading that is there from the start. */
export function PlanPage<T>({ title, intro, read, children }: { title: string; intro: (data: T) => string; read: (signal: AbortSignal) => Promise<Loaded<T>>; children: (data: T) => ReactNode }) {
  const [answer, setAnswer] = useState<Loaded<T> | null>(null);
  const [turn, setTurn] = useState(0);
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
    setAnswer(null);
    setTurn(turn + 1);
  };
  return (
    <div className={styles.page}>
      <header className={styles.head}>
        <h1 className={styles.title}>{title}</h1>
        {answer?.kind === 'ready' ? <p className={styles.intro}>{intro(answer.data)}</p> : null}
      </header>
      {answer?.kind === 'ready' ? children(answer.data) : <PlanState answer={answer} retry={retry} />}
    </div>
  );
}

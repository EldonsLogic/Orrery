import { useCallback, useEffect, useRef, useState } from 'react';
import { approveItems, type Text } from '../../demo/company';
import { readPractice, type Held, type PracticeAnswer } from './port';

/**
 * The judge's decisions on what waits: `sending` are the ids on their way, `result` what became of the latest ones.
 * `failed`: the list read afterwards does not show them. `unknown`: no answer, and no list either; `refresh` reads again.
 */
export type Desk = {
  approve: (items: ReadonlyArray<Held>) => void;
  sending: ReadonlyArray<string>;
  result: { kind: 'approved'; items: ReadonlyArray<Held> } | { kind: 'refused'; message: Text } | { kind: 'failed' } | { kind: 'unknown' } | null;
  refresh: () => void;
};

/** The practice company and the way to approve in it. After a decision the company is read again: no figure is made here. */
export function usePractice() {
  const [answer, setAnswer] = useState<PracticeAnswer | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [sending, setSending] = useState<Desk['sending']>([]);
  const [result, setResult] = useState<Desk['result']>(null);
  const busy = useRef(false); // two presses in one moment are one decision

  const show = useCallback((a: PracticeAnswer) => {
    if (a.kind === 'signedOut') window.location.replace('/demo/');
    else setAnswer(a);
  }, []);

  useEffect(() => {
    const abort = new AbortController();
    setAnswer(null);
    setResult(null);
    void readPractice(abort.signal).then((a) => {
      if (!abort.signal.aborted) show(a);
    });
    return () => abort.abort();
  }, [attempt, show]);

  const approve = async (items: ReadonlyArray<Held>) => {
    if (busy.current || items.length === 0 || answer?.kind !== 'ready') return;
    busy.current = true;
    setSending(items.map((i) => i.id));
    const said = await approveItems(items.map((i) => i.id), answer.data.planDigest);
    // Read again whatever the answer was: the list on screen is then what the service holds.
    const now = said.kind === 'signedOut' ? said : await readPractice();
    busy.current = false;
    setSending([]);
    // A refusal is the service's own word. Anything else is approved only if the list of this plan, read afterwards, says so:
    // an answer can be lost after the service did the work.
    const listed = now.kind === 'ready' && now.data.planDigest === answer.data.planDigest && items.every((i) => now.data.approved.includes(i.id));
    // No answer and no list: the list from before stays, under words that say so.
    const unknown = said.kind === 'error' && (now.kind === 'error' || now.kind === 'refused');
    setResult(said.kind === 'refused' ? { kind: 'refused', message: said.message } : listed ? { kind: 'approved', items } : unknown ? { kind: 'unknown' } : { kind: 'failed' });
    if (!unknown) show(now);
  };

  const retry = () => setAttempt((n) => n + 1);
  const desk: Desk = { approve: (items) => void approve(items), sending, result, refresh: retry };
  return { answer, retry, desk };
}

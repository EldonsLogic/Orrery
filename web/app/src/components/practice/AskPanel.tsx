'use client';

import Link from 'next/link';
import { useContext, useEffect, useRef, useState, type FormEvent } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Button, Spinner, TextField } from '../../ui';
import { plainText } from '../../chat/text';
import { InlineAskContext } from '../shell/inlineAsk';
import { AskAnswer, AskChoices } from './AskAnswer';
import { MAX_QUESTION, QUESTIONS, sendQuestion, type AskReply, type AskRequest, type Refusal } from './AskPort';
import { inLocale } from './words';
import styles from './Ask.module.css';

const FIRST_QUESTIONS = 6;
type Shown = { kind: 'ready'; turn: number; asked: string | null; request: AskRequest; lang: 'ar' | 'en'; data: AskReply } | { kind: 'refusal'; answer: Refusal } | null;

/**
 * "Ask your practice company" of the online judge demo (WEB-062). A question goes to the demo's own service, which answers it by code;
 * the page shows the figure, how it was worked out and where to see it. Read only. `heading` is the level of the panel's title.
 */
export function AskPanel({ heading: Heading = 'h1' }: { heading?: 'h1' | 'h2' }) {
  const Sub = Heading === 'h1' ? 'h2' : 'h3';
  const t = useTranslations('practiceAsk');
  const locale = useLocale() === 'ar' ? 'ar' : 'en';
  const [text, setText] = useState('');
  const [empty, setEmpty] = useState(false);
  const [working, setWorking] = useState(false);
  const [second, setSecond] = useState(false); // another question was asked while one is being worked out
  const [all, setAll] = useState(false);
  const [shown, setShown] = useState<Shown>(null);
  const [taken, setTaken] = useState(false); // an answer went away with its language, and the line above the answers says so
  const [heard, setHeard] = useState(''); // the title of an answer that came while the visitor was elsewhere, for a screen reader
  const last = useRef<{ request: AskRequest; asked: string | null } | null>(null);
  const running = useRef<AbortController | null>(null);
  const turn = useRef(0); // a new answer starts with its first rows
  const title = useRef<HTMLHeadingElement>(null);
  const head = useRef<HTMLHeadingElement>(null);
  const from = useRef<Element | null>(null); // where the visitor was when they asked, until they type again

  const reportInlineAsk = useContext(InlineAskContext);

  useEffect(() => () => running.current?.abort(), []);
  // This page is itself a place to ask, so the shell keeps its phone dock away for as long as it is open.
  useEffect(() => {
    reportInlineAsk(true);
    return () => reportInlineAsk(false);
  }, [reportInlineAsk]);
  useEffect(() => {
    if (!shown) return;
    const at = document.activeElement;
    const lost = !at || at === document.body; // the button that asked went away with what was there before
    // The answer stands above what asked for it, so it takes the reading place of somebody who still waits there. Who has moved on keeps theirs.
    if (shown.kind === 'ready' && (lost || at === from.current)) title.current?.focus();
    else if (shown.kind === 'ready') setHeard(title.current?.textContent ?? '');
    else if (lost) head.current?.focus();
  }, [shown]);

  const ask = async (request: AskRequest, asked: string | null = null, again = false) => {
    if (running.current) return setSecond(true); // one question at a time, and the line above the answers says so
    const abort = new AbortController();
    running.current = abort;
    last.current = { request, asked };
    from.current = again ? null : document.activeElement; // who changes the language stays at the switch
    setHeard('');
    setTaken(false);
    setWorking(true);
    setEmpty(false);
    const answer = await sendQuestion(request, locale, abort.signal);
    if (abort.signal.aborted) return;
    running.current = null;
    setWorking(false);
    setSecond(false);
    if (answer.kind === 'signedOut') window.location.replace('/demo/');
    else if (answer.kind === 'ready') {
      setShown({ kind: 'ready', turn: ++turn.current, asked, request, lang: locale, data: answer.data });
      if (asked) setText((now) => (plainText(now).trim() === asked ? '' : now)); // what was typed meanwhile stays
    } else setShown({ kind: 'refusal', answer });
  };
  // The line that an answer went names the language before this one, so the next change drops it. It runs before the effect that sets it.
  useEffect(() => setTaken(false), [locale]);
  // An answer is written in the language it was asked in. In another one the same request goes out again if code alone reads it, so the
  // question and its figure stay. What an AI has read, or may have read, is not asked a second time: the answer goes, the words come back.
  // An answer that was on its way when the language changed meets the same rule when it arrives.
  useEffect(() => {
    if (shown?.kind !== 'ready' || shown.lang === locale || running.current) return;
    const { asked, data, request } = shown;
    if ('question' in request || ('by' in data && data.by === 'code')) return void ask(request, asked, true);
    setShown(null);
    setTaken(true);
    setHeard(''); // its title went with it
    setText((now) => (plainText(now).trim() ? now : (asked ?? '')));
  }, [locale, shown]);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const words = plainText(text).trim();
    if (words) void ask({ text: words }, words);
    else setEmpty(true);
  };

  const refusal = (r: Refusal) => {
    if (r.kind === 'notApproved') {
      return (
        <Alert tone="info" title={t('notApproved')}>
          <Link href="/approval/">{t('toApproval')}</Link>
        </Alert>
      );
    }
    if (r.kind === 'refused') {
      return (
        <Alert tone="warning" title={t('refused')}>
          <p>{inLocale(r.message, locale)}</p>
          <Link href="/chat/">{t('back')}</Link>
        </Alert>
      );
    }
    if (r.kind === 'dailyLimit') return <Alert tone="warning" title={t('dailyLimit')} />;
    return (
      <Alert tone={r.kind === 'busy' ? 'warning' : 'danger'} title={t(r.kind !== 'busy' ? 'error' : r.making ? 'making' : 'busy')}>
        {r.kind === 'busy' ? null : <p>{t('errorText')}</p>}
        <Button variant="secondary" size="sm" className={styles.retry} aria-busy={working || undefined} onClick={() => last.current && void ask(last.current.request, last.current.asked)}>
          {working ? <Spinner decorative /> : null}
          {t('retry')}
        </Button>
      </Alert>
    );
  };

  return (
    <section className={styles.panel} aria-labelledby="practice-ask">
      <header className={styles.head}>
        <Heading id="practice-ask" ref={head} tabIndex={-1} className={Heading === 'h1' ? styles.title : styles.heading}>
          {t('title')}
        </Heading>
        <p className={styles.intro}>{t('intro')}</p>
      </header>
      <form className={styles.form} onSubmit={submit} noValidate>
        <TextField
          label={t('label')}
          hint={t('hint')}
          error={empty ? t('empty') : undefined}
          value={text}
          maxLength={MAX_QUESTION}
          autoComplete="off"
          enterKeyHint="send"
          // Only a letter decides the direction; without one the box keeps the page's.
          dir={/\p{L}/u.test(text) ? 'auto' : locale === 'ar' ? 'rtl' : 'ltr'}
          className={styles.box}
          onChange={(e) => {
            setText(e.target.value);
            from.current = null;
            setTaken(false);
            setEmpty(false);
          }}
        />
        {/* Busy buttons stay enabled, so that they keep the focus; see `ask`. */}
        <Button type="submit" className={styles.send} aria-busy={working || undefined}>
          {working ? <Spinner decorative /> : null}
          {t('send')}
        </Button>
      </form>
      <p role="status" className={working || taken ? styles.status : styles.heard}>
        {working ? (
          <>
            <Spinner decorative /> {t('working')} {second ? t('oneAtATime') : null}
          </>
        ) : taken ? t('otherLanguage') : heard}
      </p>
      {shown?.kind === 'ready' ? <AskAnswer key={shown.turn} asked={shown.asked} reply={shown.data} titleRef={title} heading={Sub} onAsk={(r) => void ask(r)} /> : null}
      {shown?.kind === 'refusal' ? refusal(shown.answer) : null}
      <div className={styles.suggestions}>
        <Sub className={styles.subheading}>{t('suggestions')}</Sub>
        <AskChoices near={QUESTIONS.slice(0, all ? undefined : FIRST_QUESTIONS).map((question) => ({ question }))} onAsk={(r) => void ask(r)} />
        <div>
          <Button variant="ghost" size="sm" aria-expanded={all} onClick={() => setAll((v) => !v)}>
            {t(all ? 'fewer' : 'all')}
          </Button>
        </div>
      </div>
    </section>
  );
}

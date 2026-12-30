'use client';

import Link from 'next/link';
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { PracticeStates } from '../components/practice/PracticeStates';
import { inLocale } from '../components/practice/words';
import practice from '../components/practice/Practice.module.css';
import { recordHref } from '../records/href';
import { Button, Select, TextField } from '../ui';
import { leaveIfSignedOut } from './PlanPage';
import { MOST, search, type Found, type Loaded, type RoleWord } from './port';
import styles from './PlanTools.module.css';

function Results({ data }: { data: Found }) {
  const t = useTranslations('demoSearch');
  const locale = useLocale();
  const list = (names: Found['sees']) => names.map((n) => inLocale(n, locale)).join(locale === 'ar' ? '، ' : ', ');
  return (
    <section className={practice.section} aria-labelledby="search-results">
      <h2 id="search-results" className={practice.heading}>{t('results')}</h2>
      <p className={practice.quiet}>
        {t('sees')}: {list(data.sees)}
      </p>
      <p role="status">{data.hits.length ? t(data.hits.length === MOST ? 'first' : 'found', { count: data.hits.length }) : t('nothing')}</p>
      {data.hits.length ? (
        <ul className={practice.steps}>
          {data.hits.map((h) => (
            <li key={h.id} className={styles.hit}>
              <Link href={recordHref(h.kind, h.id)} className={practice.inlineLink}>
                <bdi>{inLocale(h.name, locale)}</bdi>
              </Link>
              <span className={practice.quiet}>
                {inLocale(h.type, locale)} <bdi dir="ltr">{h.id}</bdi>
              </span>
              <span className={practice.quiet}>
                {t('matched')}: {list(h.matched)}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}

/** Search in the names of the practice company as one role of the plan. It starts with an example, so the first look shows what a role sees. */
export function RoleSearch() {
  const t = useTranslations('demoSearch');
  const locale = useLocale();
  const example = t('example');
  // Until the visitor types, the box follows the page's language: the saved one is applied after the first drawing.
  const [typed, setTyped] = useState<string | null>(null);
  const text = typed ?? example;
  const [role, setRole] = useState<RoleWord>('owner');
  const latest = useRef({ role, typed });
  latest.current = { role, typed };
  const [roles, setRoles] = useState<Found['roles']>([]);
  const [answer, setAnswer] = useState<Loaded<Found> | null>(null);
  const asking = useRef<AbortController | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  // A new language can change the words searched: what was found for the old ones does not stand under them.
  const [drawn, setDrawn] = useState(example);
  if (drawn !== example) {
    setDrawn(example);
    setAnswer(null);
  }
  // Only the search's own refusal is about the words or the role; a busy service or a refused plan is not the visitor's fault.
  const wrong = answer?.kind === 'refused' && answer.code === 'PRACTICE-SEARCH' ? answer : null;

  const run = useCallback(async (as: RoleWord, words: string) => {
    asking.current?.abort();
    const abort = (asking.current = new AbortController());
    const found = await search(as, words, abort.signal);
    if (abort.signal.aborted) return;
    leaveIfSignedOut(found);
    if (found.kind === 'ready') setRoles(found.data.roles);
    setAnswer(found);
  }, []);
  useEffect(() => {
    void run(latest.current.role, latest.current.typed ?? example);
    return () => asking.current?.abort();
  }, [run, example]);

  const send = (e: FormEvent) => {
    e.preventDefault();
    setAnswer(null); // old results must not stand under new words
    void run(role, text);
  };
  const as = (word: RoleWord) => {
    setRole(word);
    setAnswer(null); // the old role's results must not stand under the new one
    void run(word, text);
  };
  const next = roles[(roles.findIndex((r) => r.role === role) + 1) % roles.length];
  return (
    <div className={practice.page}>
      <header className={practice.head}>
        <h1 ref={heading} tabIndex={-1} className={practice.title}>{t('title')}</h1>
        <p className={practice.intro}>{t('intro')}</p>
      </header>
      {roles.length ? (
        <form onSubmit={send} className={styles.search} autoComplete="off">
          <TextField label={t('text')} value={text} maxLength={60} onChange={(e) => setTyped(e.target.value)} error={wrong ? inLocale(wrong.message, locale) : undefined} className={styles.box} />
          <Select label={t('role')} hint={t('roleNote')} value={role} onChange={(e) => as(e.target.value as RoleWord)}>
            {roles.map((r) => (
              <option key={r.role} value={r.role}>{inLocale(r.label, locale)}</option>
            ))}
          </Select>
          <Button type="submit" variant="primary" className={styles.send}>{t('send')}</Button>
        </form>
      ) : null}
      {answer?.kind === 'ready' ? <Results data={answer.data} /> : wrong && roles.length ? null : (
        <PracticeStates
          answer={answer}
          retry={() => {
            heading.current?.focus();
            setAnswer(null);
            void run(role, text);
          }}
        />
      )}
      {next && next.role !== role ? <Button variant="secondary" className={styles.again} onClick={() => as(next.role)}>{t('as', { role: inLocale(next.label, locale) })}</Button> : null}
    </div>
  );
}

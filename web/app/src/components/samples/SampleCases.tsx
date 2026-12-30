'use client';

import { useState, type ReactNode } from 'react';
import { Alert, Badge, Card, Select, type BadgeTone } from '../../ui';
import practice from '../practice/Practice.module.css';
import styles from './Samples.module.css';

export type Case = { id: string; name: string; came: ReactNode; tone: BadgeTone; verdict: string; why: ReactNode; note?: string };

type Props = {
  title: string;
  intro: string;
  choose: string;
  came: string;
  did: string;
  unreadable: string;
  /** Null when the example's file does not have the shape the page reads. */
  cases: Case[] | null;
  first?: string;
};

/** Choose a case: what came in, what Seshna did with it and why (WEB-062). */
export function SampleCases({ title, intro, choose, came, did, unreadable, cases, first }: Props) {
  const [id, setId] = useState<string>(); // until then `first`, which may follow the language
  const chosen = cases?.find((c) => c.id === (id ?? first)) ?? cases?.[0];
  return (
    <div className={practice.page}>
      <header className={practice.head}>
        <h1 className={practice.title}>{title}</h1>
        <p className={practice.intro}>{intro}</p>
      </header>
      {cases && chosen ? (
        <>
          <Select label={choose} className={styles.choose} value={chosen.id} onChange={(e) => setId(e.target.value)}>
            {cases.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </Select>
          <Card as="section" className={practice.stack} aria-labelledby="case-came">
            <h2 id="case-came" className={practice.subheading}>
              {came}
            </h2>
            <div className={styles.text}>{chosen.came}</div>
          </Card>
          <div role="status">
            <Card as="section" className={practice.stack} aria-labelledby="case-did">
              <h2 id="case-did" className={practice.subheading}>
                {did}
              </h2>
              <p>
                <Badge tone={chosen.tone}>{chosen.verdict}</Badge>
              </p>
              <div className={styles.text}>{chosen.why}</div>
            </Card>
          </div>
          {chosen.note ? <p className={practice.note}>{chosen.note}</p> : null}
        </>
      ) : (
        <Alert tone="warning" title={unreadable}><span hidden data-page-state="error" /></Alert>
      )}
    </div>
  );
}

'use client';

import { useLocale, useTranslations } from 'next-intl';
import { figureText } from '../../reports/format';
import { connections, controls, memory, type Connections as ConnectionsData, type Controls as ControlsData, type Memory as MemoryData } from '../../samples/samples';
import { SampleCases, type Case } from './SampleCases';
import practice from '../practice/Practice.module.css';
import styles from './Samples.module.css';

const MESSAGES = ['invoice', 'reply', 'neverAgreed', 'askedToStop', 'lateReply', 'link'];
// Why the send check refused, by its code.
const REFUSALS: Record<string, string> = { 'EML-004': 'noConsent', 'MSG-005': 'noConsent', 'EML-005': 'stopped', 'MSG-006': 'stopped', 'MSG-003': 'late', 'EML-009': 'content', 'MSG-009': 'content' };
const NOTES = ['language', 'word', 'document', 'password'];
const ENTRIES: Record<string, string> = { 'plan.approved': 'planApproved', 'invoice.approved': 'invoiceApproved', 'invoice.deleted': 'invoiceDeleted', 'user.invited': 'userInvited' };

/** The send checks of email and messages: made-up messages through the two connectors' sandboxes. */
export function Connections({ data = connections }: { data?: ConnectionsData | null }) {
  const t = useTranslations('demoConnections');
  const cases = data?.cases.map((c): Case => {
    const name = t(MESSAGES.includes(c.id) ? c.id : 'unknownCase');
    const allowed = c.outcome === 'allowed';
    return {
      id: c.id,
      name,
      came: <p>{name}</p>,
      tone: allowed ? 'success' : 'danger',
      verdict: t(allowed ? 'allowed' : 'refused'),
      why: <p>{t(allowed ? 'passed' : (REFUSALS[c.code ?? ''] ?? 'other'))}</p>,
    };
  });
  return (
    <SampleCases title={t('title')} intro={t('intro')} choose={t('choose')} came={t('came')} did={t('did')} unreadable={t('unreadable')} cases={cases ?? null} first="neverAgreed" />
  );
}

// The marks masking leaves, each kept together and left to right inside Arabic text.
const marked = (text: string) =>
  text.split(/(\[pd:[a-z]+\])/).map((part, i) =>
    i % 2 ? (
      <bdi key={i} dir="ltr" className={styles.mask}>
        {part}
      </bdi>
    ) : (
      part
    ),
  );

/** Masked text before and after, and what the memory does with four notes. */
export function Memory({ data = memory }: { data?: MemoryData | null }) {
  const t = useTranslations('demoMemory');
  const locale = useLocale();
  const masking = data?.masking.map((m): Case => ({
    id: m.lang,
    name: t(m.lang === 'ar' ? 'maskAr' : 'maskEn'),
    came: (
      <p lang={m.lang} dir="auto">
        {m.before}
      </p>
    ),
    tone: 'success',
    verdict: t('maskedShort'),
    why: (
      <>
        <p>{t('masked')}</p>
        <p className={practice.quiet}>{t('after')}</p>
        <p lang={m.lang} dir={m.lang === 'ar' ? 'rtl' : 'ltr'}>
          {marked(m.after)}
        </p>
      </>
    ),
    note: t('madeUp'),
  }));
  const notes = data?.notes.map((n): Case => {
    const name = t(NOTES.includes(n.id) ? n.id : 'unknownCase');
    const said = n.outcome === 'refused' ? (n.code === 'secret_detected' ? 'refusedSecret' : 'refused') : n.outcome;
    return {
      id: n.id,
      name,
      came: n.text === null ? <p>{t('hidden')}</p> : <p dir="auto">{n.text}</p>,
      tone: n.outcome === 'kept' ? 'success' : n.outcome === 'setAside' ? 'warning' : 'danger',
      verdict: t(`${n.outcome}Short`),
      why: <p>{t(said)}</p>,
      note: t('note'),
    };
  });
  return (
    <SampleCases
      title={t('title')}
      intro={t('intro')}
      choose={t('choose')}
      came={t('came')}
      did={t('did')}
      unreadable={t('unreadable')}
      cases={masking && notes ? [...masking, ...notes] : null}
      first={locale === 'ar' ? 'ar' : 'en'}
    />
  );
}

/** Four of the platform's own controls, each run in memory with made-up figures. */
export function Controls({ data = controls }: { data?: ControlsData | null }) {
  const t = useTranslations('demoControls');
  const locale = useLocale();
  const n = (value: number) => figureText(String(value), locale, 'latn');
  let cases: Case[] | null = null;
  if (data) {
    const { budget, audit, usage } = data;
    const entry = (action: string) => t(ENTRIES[action] ?? 'otherEntry');
    const state = (on: boolean | undefined) => t(on ? 'on' : 'off');
    cases = [
      {
        id: 'budget',
        name: t('budget'),
        came: <p>{t('budgetCame', { limit: n(budget.limit), used: n(budget.used), asked: n(budget.asked) })}</p>,
        tone: 'danger',
        verdict: t('budgetVerdict'),
        why: <p>{t('budgetWhy')}</p>,
      },
      {
        id: 'audit',
        name: t('audit'),
        came: (
          <>
            <p>{t('auditCame', { count: audit.passed, changed: audit.changed })}</p>
            <ol className={styles.lines}>
              {audit.entries.map((a, i) => (
                <li key={a}>{i + 1 === audit.changed ? t('changedEntry', { was: entry(a), now: entry(audit.changedTo) }) : entry(a)}</li>
              ))}
            </ol>
          </>
        ),
        tone: 'warning',
        verdict: t('auditVerdict'),
        why: <p>{t('auditWhy', { changed: audit.changed })}</p>,
      },
      {
        id: 'switch',
        name: t('switch'),
        came: <p>{t('switchCame')}</p>,
        tone: 'warning',
        verdict: t('switchVerdict'),
        why: (
          <>
            <p>{t('switchWhy')}</p>
            <ul className={styles.lines}>
              {data.switch.before.map((on, i) => (
                <li key={i}>{t('company', { n: i + 1, before: state(on), after: state(data.switch.after[i]) })}</li>
              ))}
            </ul>
          </>
        ),
      },
      {
        id: 'usage',
        name: t('usage'),
        came: <p>{t('usageCame', { allowance: n(usage.allowance), used: n(usage.used), asked: n(usage.asked) })}</p>,
        tone: 'danger',
        verdict: t('usageVerdict'),
        why: <p>{t('usageWhy', { asked: n(usage.asked) })}</p>,
      },
    ];
  }
  return <SampleCases title={t('title')} intro={t('intro')} choose={t('choose')} came={t('came')} did={t('did')} unreadable={t('unreadable')} cases={cases} />;
}

'use client';

import { useLocale, useTranslations } from 'next-intl';
import { connections, memory, type Connections as ConnectionsData, type Memory as MemoryData } from '../../samples/samples';
import { SampleCases, type Case } from './SampleCases';
import styles from './Samples.module.css';

const MESSAGES = ['invoice', 'reply', 'neverAgreed', 'askedToStop', 'lateReply', 'link'];
// Why the send check refused, by its code.
const REFUSALS: Record<string, string> = { 'EML-004': 'noConsent', 'MSG-005': 'noConsent', 'EML-005': 'stopped', 'MSG-006': 'stopped', 'MSG-003': 'late', 'EML-009': 'content', 'MSG-009': 'content' };
const NOTES = ['language', 'word', 'document', 'password'];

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
        <p>{t('after')}</p>
        <p lang={m.lang} dir={m.lang === 'ar' ? 'rtl' : 'ltr'}>
          {marked(m.after)}
        </p>
      </>
    ),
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
    };
  });
  return (
    <SampleCases
      title={t('title')}
      intro={t('intro')}
      note={t('note')}
      choose={t('choose')}
      came={t('came')}
      did={t('did')}
      unreadable={t('unreadable')}
      cases={masking && notes ? [...masking, ...notes] : null}
      first={locale === 'ar' ? 'ar' : 'en'}
    />
  );
}

'use client';

import { useEffect, useRef, useState } from 'react';
import { useMessages, useTranslations } from 'next-intl';
import { Alert, Badge, Button, TextField } from '../../ui';
import { normalizeDigits } from '../../ui/dateLogic';
import { countClasses, outcomeMessageKey, publishState, runConfirm, slots, stageIcon, stageOf, stageTone, type Outcome, type PendingAction, type Slot } from '../../packpublish/model';
import type { PackPublishPort } from '../../packpublish/port';
import type { Me, PackDraft } from '../../packpublish/types';
import { plainText } from '../../factory/text';
import { onlineDemo } from '../../lib/live';
import styles from './PackPublish.module.css';

/** Plain words for the made-up fields and files of the sample drafts; a real draft's own identifiers are shown as they are. */
const SAMPLE_FIELDS: Record<string, string> = {
  'sampleRates.standard': 'standard', 'sampleRates.reduced': 'reduced', 'sampleThresholds.registration': 'registration', 'sampleReturn.showZeroRows': 'zeroRows',
  'sampleInvoice.buyerReference': 'buyerReference', 'sampleLabels.reducedRate': 'reducedLabel', 'sampleCalendar.weekendDays': 'weekend',
};
const SAMPLE_FILES: Record<string, string> = {
  'tax/rates.json': 'taxRates', 'reports/return.json': 'return', 'einvoice/fields.json': 'invoiceFields', 'labels.json': 'labels', 'calendar.json': 'calendar',
};

/** Untrusted text: plain text in a <bdi>, never HTML. Identifiers, paths and values are code-like: left to right. */
const P = ({ v, max }: { v: unknown; max?: number }) => (
  <bdi dir="auto" className={styles.plain}>{plainText(v, max)}</bdi>
);
/** Always in full: a value cut on screen would be signed unseen. */
const Code = ({ v }: { v: unknown }) => (
  <bdi dir="ltr" className={styles.code}>{plainText(v, Infinity)}</bdi>
);
/** A fingerprint in full, always after its label: marked as a code, as the screens' word check asks (ui/machineWords). */
const Fingerprint = ({ v }: { v: string }) => <span data-code><Code v={v} /></span>;

type Pending = PendingAction;
const CODE = /^[0-9]{6,8}$/;

/** The result of the last confirmed action: a sentence for a refusal (never the code), a success line only for a success. */
export function OutcomeAlert({ outcome }: { outcome: Outcome | null }) {
  const t = useTranslations('console.packs');
  const te = useTranslations('console.packs.errors');
  const tg = useTranslations('shell.group');
  const errors = useMessages() as { console: { packs: { errors: Record<string, string> } } };
  if (!outcome) return null;
  if (outcome.kind !== 'error' && onlineDemo()) return <Alert tone="info">{tg('notSaved')}</Alert>; // the online judge demo keeps nothing of it (WEB-062)
  if (outcome.kind === 'signed') return <Alert tone="success">{t('done.signed')}</Alert>;
  if (outcome.kind === 'published') return <Alert tone="success">{t('done.published')}</Alert>;
  return <Alert tone="danger" title={t('refusedTitle')}>{te(outcomeMessageKey(outcome.code, errors.console.packs.errors))}</Alert>;
}

type Props = { draft: PackDraft; me: Me; port: PackPublishPort; locale: 'ar' | 'en'; onDone: () => void };

/** One draft: header, evidence, the diff, the two sign-off slots, publish. Every button only calls the injected port;
 *  a button that is off says why, and a refusal from the server is shown as a sentence that names the field and the fix. */
export function PackDetail({ draft, me, port, locale, onDone }: Props) {
  const t = useTranslations('console.packs');
  const [pending, setPending] = useState<Pending | null>(null);
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [outcome, setOutcome] = useState<Outcome | null>(null);

  const fmt = (iso: string) =>
    new Intl.DateTimeFormat(locale, { dateStyle: 'medium', timeStyle: 'short', timeZone: 'UTC' }).format(new Date(iso));
  const stage = stageOf(draft);
  const counts = countClasses(draft);
  const pub = publishState(draft, me);

  // A confirm that finishes after this detail was cleaned up sets no state here; a success still reloads the list.
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);
  const ready = !port.live || CODE.test(code.trim());
  const confirm = () => {
    if (!ready) return;
    setCode(''); // a code works once
    void runConfirm({ port, draft, code: code.trim(), pending, busy, isActive: () => alive.current, setBusy, setPending, setOutcome, onDone });
  };

  // Focus follows the confirm prompt and comes back: to the button used, or to the draft's heading once that button is off.
  // It goes to the prompt itself, never to its confirm button: a held Enter key would repeat onto that button and sign or publish.
  const prompt = useRef<HTMLDivElement>(null);
  const used = useRef<HTMLButtonElement | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (pending) return prompt.current?.focus();
    const from = used.current;
    if (!from) return;
    used.current = null;
    if (document.activeElement !== document.body) return;
    const done = outcome?.kind === 'signed' || outcome?.kind === 'published';
    (!done && from.isConnected && !from.disabled ? from : heading.current)?.focus();
  }, [pending, outcome]);

  const slotCard = (s: Slot) => {
    const id = `why-${draft.id}-${s.role}`;
    return (
      <li key={s.role} className={styles.slot} data-done={s.signedBy ? 'true' : 'false'}>
        <span className={styles.slotRole}>{t(`roles.${s.role}`)}</span>
        {s.signedBy ? (
          <>
            <Badge tone="success" icon="✓">{t('slot.signed')}</Badge>
            <span><P v={s.signedBy} max={80} /></span>
            <span className={styles.note}>{s.signedAt ? fmt(s.signedAt) : ''}</span>
          </>
        ) : (
          <>
            <Badge tone="neutral" icon="○">{t('slot.waiting')}</Badge>
            <Button variant="secondary" disabled={!s.canSign || pending !== null} aria-describedby={s.canSign ? undefined : id} onClick={(e) => { used.current = e.currentTarget; setOutcome(null); setPending({ kind: 'sign', role: s.role }); }}>
              {t('slot.sign', { role: t(`roles.${s.role}`) })}
            </Button>
            {s.canSign || !s.why ? null : <p id={id} className={styles.why}>{t(`slot.why.${s.why}`)}</p>}
          </>
        )}
      </li>
    );
  };

  const publishWhyId = `why-${draft.id}-publish`;
  return (
    <div className={styles.detail}>
      <header className={styles.block}>
        <div className={styles.head}>
          <h2 ref={heading} tabIndex={-1}>{t('detail.heading', { country: t(`countries.${draft.country}`), version: draft.version })}</h2>
          <Badge tone={stageTone(stage)} icon={stageIcon(stage)}>{t(`stage.${stage}`)}</Badge>
          {draft.changeKind === 'urgent' ? <Badge tone="danger" icon="!">{t('kind.urgent')}</Badge> : null}
        </div>
        <dl className={styles.facts}>
          <dt>{t('detail.id')}</dt>
          <dd><Code v={draft.id} /></dd>
          <dt>{t('detail.pack')}</dt>
          <dd><Code v={draft.packId} /></dd>
          <dt>{t('detail.from')}</dt>
          <dd><Code v={draft.baseVersion} /> <span aria-hidden="true" className={styles.arrow}>→</span> <Code v={draft.version} /></dd>
          <dt>{t('detail.kind')}</dt>
          <dd>{t(`kind.${draft.changeKind}`)}</dd>
          <dt>{t('detail.baseDigest', { version: draft.baseVersion })}</dt>
          <dd><Fingerprint v={draft.baseDigest} /></dd>
          <dt>{t('detail.statementDigest')}</dt>
          <dd><Fingerprint v={draft.statementDigest} /></dd>
          {draft.publishedAt ? (<><dt>{t('detail.publishedAt')}</dt><dd>{fmt(draft.publishedAt)}</dd></>) : null}
        </dl>
      </header>

      {draft.changeKind === 'urgent' ? (
        <Alert tone="warning" title={t('urgent.title')}>
          <p>{t('urgent.body')}</p>
          <p>{t('urgent.review')} <Code v={draft.reviewRef} /></p>
        </Alert>
      ) : null}

      <section className={styles.block} aria-labelledby={`ev-${draft.id}`}>
        <h3 id={`ev-${draft.id}`}>{t('evidence.title')}</h3>
        {draft.status === 'draft' ? <p className={styles.note}>{t('evidence.check')}</p> : null}
        <ul className={styles.evidence}>
          {draft.evidence.map((e) => (
            <li key={e.id} className={styles.evItem}>
              <span><P v={e.note} max={200} /></span>
              <span className={styles.note}><Code v={e.id} /></span>
              <span className={styles.note}>{t('evidence.fingerprint')} <Fingerprint v={e.sha256} /></span>
            </li>
          ))}
        </ul>
      </section>

      <section className={styles.block} aria-labelledby={`diff-${draft.id}`}>
        <h3 id={`diff-${draft.id}`}>{t('diff.title')}</h3>
        {draft.basePublished ? null : <Alert tone="warning">{t('diff.firstVersion')}</Alert>}
        <p className={styles.note}>{t('diff.summary', { statutory: counts.statutory, productChoice: counts.productChoice })}</p>
        <div className={styles.tableWrap}>
          <table className={styles.table} aria-label={t('diff.caption')}>
            <thead>
              <tr>
                <th scope="col">{t('diff.field')}</th>
                <th scope="col">{t('diff.before')}</th>
                <th scope="col">{t('diff.after')}</th>
                <th scope="col">{t('diff.class')}</th>
              </tr>
            </thead>
            <tbody>
              {draft.changes.map((c) => (
                <tr key={`${c.path}:${c.field}`}>
                  <th scope="row">{Object.hasOwn(SAMPLE_FIELDS, c.field) ? t(`sampleFields.${SAMPLE_FIELDS[c.field]}`) : <Code v={c.field} />}<br /><span className={styles.note}>{Object.hasOwn(SAMPLE_FIELDS, c.field) && Object.hasOwn(SAMPLE_FILES, c.path) ? t(`sampleFiles.${SAMPLE_FILES[c.path]}`) : <Code v={c.path} />}</span></th>
                  <td className={styles.before}>{c.before === null ? t('diff.none') : <Code v={c.before} />}</td>
                  <td className={styles.after}>{c.after === null ? t('diff.none') : <Code v={c.after} />}</td>
                  <td><Badge tone={c.class === 'statutory' ? 'warning' : 'neutral'} icon={c.class === 'statutory' ? '§' : '·'}>{t(`diff.classes.${c.class}`)}</Badge></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className={styles.note}>{t('diff.locked')}</p>
      </section>

      <section className={styles.block} aria-labelledby={`so-${draft.id}`}>
        <h3 id={`so-${draft.id}`}>{t('signoff.title')}</h3>
        <p className={styles.note}>{t('signoff.rule')}</p>
        <ul className={styles.slots}>{slots(draft, me).map(slotCard)}</ul>
      </section>

      {pending ? (
        <Alert tone="warning" ref={prompt} role="dialog" tabIndex={-1} aria-labelledby={`ask-${draft.id}`} aria-describedby={`ask-body-${draft.id}`} title={<span id={`ask-${draft.id}`}>{pending.kind === 'sign' ? t('stepUp.title') : t('publishConfirm.title')}</span>} data-testid="confirm">
          <p id={`ask-body-${draft.id}`}>
            {pending.kind === 'sign'
              ? t(port.live ? 'stepUp.bodyLive' : 'stepUp.body', { role: t(`roles.${pending.role}`) })
              : t('publishConfirm.body', { country: t(`countries.${draft.country}`), version: draft.version })}
          </p>
          {port.live ? (
            <TextField label={t('stepUp.code')} hint={t('stepUp.codeHint')} inputMode="numeric" autoComplete="one-time-code" maxLength={8} dir="ltr" value={code} disabled={busy}
              onChange={(e) => setCode(normalizeDigits(e.target.value))} onKeyDown={(e) => { if (e.key === 'Enter' && !e.repeat) confirm(); }} />
          ) : null}
          <div className={styles.buttons}>
            <Button loading={busy} disabled={!ready} onClick={confirm}>
              {pending.kind === 'sign' ? t('stepUp.confirm') : t('publishConfirm.confirm')}
            </Button>
            <Button variant="ghost" disabled={busy} onClick={() => { setCode(''); setPending(null); }}>{t('cancel')}</Button>
          </div>
        </Alert>
      ) : null}

      <div className={styles.block}>
        <div className={styles.buttons}>
          <Button disabled={!pub.enabled || pending !== null} aria-describedby={pub.enabled ? undefined : publishWhyId} onClick={(e) => { used.current = e.currentTarget; setOutcome(null); setPending({ kind: 'publish' }); }}>
            {t('publish')}
          </Button>
        </div>
        {pub.enabled ? null : <p id={publishWhyId} className={styles.why}>{t(`publishWhy.${pub.reason}`)}</p>}
      </div>

      <OutcomeAlert outcome={outcome} />
    </div>
  );
}

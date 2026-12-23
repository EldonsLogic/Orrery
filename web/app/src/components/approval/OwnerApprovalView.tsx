'use client';

import { useId, useState, type ReactNode } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Badge, Button, Card, Checkbox, Icon, Select, TextField } from '../../ui';
import { joinList, regionName } from '../../blueprint/format';
import { messagePath, percentText } from '../../approval/labels';
import { KNOWN_BUILD_BLOCK_CODES, parseBuildBlock } from '../../approval/buildBlock';
import { buildRequest, emptyForm, formKey, nextStatus, submitDecision, type Form, type Status } from '../../approval/decide';
import type {
  ApprovalPort, CostSection, Detail, DecisionKey, GapsSection, Loc, Money, QuoteLine, ReviewModel, SimulationSection, SummarySection, Totals,
} from '../../approval/types';
import styles from './Approval.module.css';

type Translate = (key: string, values?: Record<string, string | number>) => string;
const isolate = (v: string): string => `\u2068${v}\u2069`; // keep untrusted text from reordering what is around it

/**
 * Owner approval screen (WEB-027) over the DSC-009 view model. Port-based: decisions leave through `port` only, no
 * network here. All customer- or document-derived text is a React text child (never HTML); sentences are label keys.
 * Not wired to the live host until Q-544 and Q-505 are settled.
 */
export function OwnerApprovalView(props: { view: ReviewModel; port: ApprovalPort; initialChoice?: DecisionKey | null; origins?: ReactNode; /** What proves the owner is present, shown just above the send button (a code is short-lived). */ stepUp?: ReactNode; /** What the owner can do next on an approved plan, in place of the decision. */ approved?: ReactNode }) {
  const v = props.view;
  // The form and its status belong to one review: a different tenant, Blueprint or digest remounts the screen, so a
  // status, a pending call's result or a choice from the earlier review can never show on the new one.
  return <ApprovalScreen key={JSON.stringify([v.tenantId, v.blueprintId, v.blueprintDigest, v.quoteDigest])} {...props} />;
}

function ApprovalScreen({ view, port, initialChoice = null, origins, stepUp, approved }: { view: ReviewModel; port: ApprovalPort; initialChoice?: DecisionKey | null; origins?: ReactNode; stepUp?: ReactNode; approved?: ReactNode }) {
  const locale = useLocale();
  const t = useTranslations('ownerApproval') as unknown as Translate & { has: (k: string) => boolean };
  const say = (key: string, values?: Record<string, string | number>) => {
    const p = messagePath(key);
    return t.has(p) ? t(p, values) : t('ui.unknownLabel');
  };
  const loc = (l: Loc) => (locale === 'ar' ? l.ar || l.en : l.en || l.ar) + (l.cut ? ` ${t('ui.cut')}` : '');
  const list = (items: ReadonlyArray<string>) => joinList(items, locale);
  const block = parseBuildBlock(view.buildBlock);
  // an item id is `kind:ref`: show the localized gap kind and the ref isolated (WEB-052); an id with no known kind shows whole, isolated
  const itemParts = (id: string) => {
    const cut = id.indexOf(':');
    const kindPath = cut > 0 ? `gap.kind.${id.slice(0, cut)}` : '';
    return kindPath && t.has(kindPath) ? { kind: t(kindPath), ref: id.slice(cut + 1) } : { kind: '', ref: id };
  };
  const itemText = (id: string) => { const p = itemParts(id); return p.kind ? `${p.kind}: ${isolate(p.ref)}` : isolate(p.ref); };
  const money = (m: Money) => <bdi dir="ltr" className={styles.num}>{`${m.currency} ${m.text}`}</bdi>;
  const when = (iso: string) => {
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? iso : new Intl.DateTimeFormat(locale, { year: 'numeric', month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'UTC', timeZoneName: 'short' }).format(d);
  };

  // The form belongs to the view it was filled against: when either digest changes, the choice, reason, note and ticks are gone.
  const [stored, setStored] = useState<Form | null>(initialChoice ? emptyForm(view, initialChoice) : null);
  const [status, setStatus] = useState<Status>({ kind: 'idle' });
  const form = stored && stored.for === formKey(view) ? stored : null;
  const noteId = useId();
  const choice = form?.decision ?? null;
  const opt = view.decisions.find((d) => d.key === choice);
  const stale = status.kind === 'stale';
  const sending = status.kind === 'sending';
  const next = view.state.value === 'approved' ? approved : null;
  const ready = !!form && buildRequest(view, form) !== null && !sending && !stale;
  // Beside the send button while the form is open, where the owner is looking; otherwise at the top of the section.
  const refused = status.kind === 'error' ? <Alert tone="danger" title={t.has(`error.${status.code}`) ? t(`error.${status.code}`) : t('error.generic')} /> : null;
  const patch = (p: Partial<Form>) => form && setStored({ ...form, ...p });

  const pickChoice = (d: DecisionKey) => setStored(emptyForm(view, d));
  const send = async () => {
    if (!form || !ready) return;
    setStatus({ kind: 'sending' });
    setStatus(nextStatus(await submitDecision(port, view, form)));
  };

  // Plain words for the plan's code names: the plan's own label for a record, role or place, or ours for a module, an
  // action or a test. A code we have no words for stays as it is, so nothing in the plan is hidden.
  const planItems = view.sections.flatMap((s) => (s.id === 'summary' ? s.items : []));
  const labelOf = (kind: string, id: string) => {
    const it = planItems.find((x) => x.kind === kind && x.id === id);
    return it ? loc(it.labels) : '';
  };
  const CODE = /^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)?$/;
  const ours = (path: string, id: string) => (CODE.test(id) && t.has(`${path}.${id}`) ? t(`${path}.${id}`) : '');
  const KIND: Record<string, string> = { entity: 'entity', approverRole: 'role', escalateToRole: 'role', roles: 'role', values: 'location' };
  const plain = (key: string, v: string) => (KIND[key] ? labelOf(KIND[key], v) : ours(`value.${key}`, v)) || v;
  const itemName = (it: { kind: string; id: string; labels: Loc }) => loc(it.labels) || (it.kind === 'component' ? ours('module', it.id) : '');
  // the id is shown only where the name alone does not tell which item it is
  const needsId = (it: { kind: string; id: string; labels: Loc }) => {
    const name = itemName(it);
    return !name || planItems.some((x) => x.kind === it.kind && x.id !== it.id && itemName(x) === name);
  };
  const condition = (c: Detail) => {
    const [field, op, raw] = [String(c.field ?? ''), String(c.op ?? ''), String(c.value ?? '')];
    const number = /^\d{1,15}(\.\d{1,6})?$/.test(raw) ? new Intl.NumberFormat('en', { maximumFractionDigits: 6 }).format(Number(raw)) : raw;
    const value = field === 'discount_percent' ? `${number}%` : field === 'total_amount' && view.currency ? `${view.currency} ${number}` : number;
    return <>{plain('field', field)} {plain('op', op)} <bdi dir="ltr">{value}</bdi></>;
  };

  const detail = (d: Detail, key = 'd'): React.ReactNode => (
    <ul className={styles.detail} key={key}>
      {Object.entries(d).filter(([k, v]) => k !== 'order' && v !== null && !(Array.isArray(v) && v.length === 0)).map(([k, v]) => (
        <li key={k}>
          {t.has(`detail.${k}`) ? <span className={styles.muted}>{t(`detail.${k}`)}: </span> : null}
          {detailValue(v, k)}
        </li>
      ))}
    </ul>
  );
  const detailValue = (v: Detail[string], k: string): React.ReactNode => {
    if (typeof v === 'boolean') return t(v ? 'ui.yes' : 'ui.no');
    if (v === null) return null;
    if (k === 'conditions' && Array.isArray(v)) {
      return <ul className={styles.detail}>{v.map((x, i) => <li key={i}>{typeof x === 'object' && x !== null ? condition(x as Detail) : String(x)}</li>)}</ul>;
    }
    if (Array.isArray(v)) {
      return v.every((x) => typeof x !== 'object' && x !== null)
        ? <bdi>{new Intl.ListFormat(locale, { style: 'long', type: 'conjunction' }).format(v.map((x) => plain(k, String(x))))}</bdi>
        : v.map((x, i) => (typeof x === 'object' && x !== null ? detail(x as Detail, `${k}${i}`) : <bdi key={`${k}${i}`}>{String(x)}</bdi>));
    }
    if (typeof v === 'object') return detail(v as Detail, k);
    return <bdi>{plain(k, String(v))}</bdi>;
  };

  const summary = (s: SummarySection) => (
    <>
      <p className={styles.muted}>{say(s.introKey)}</p>
      <Card className={styles.card}>
        <p className={styles.line}>
          <span className={styles.muted}>{say(s.company.legalNameKey)}</span>
          <bdi className={styles.name}>{loc(s.company.legalName)}</bdi>
        </p>
        {s.company.tradeName ? (
          <p className={styles.line}>
            <span className={styles.muted}>{say(s.company.tradeNameKey)}</span>
            <bdi className={styles.name}>{loc(s.company.tradeName)}</bdi>
          </p>
        ) : null}
        {/^[A-Z]{2}$/.test(s.compliance.country) ? (
          <p className={styles.line}>
            <span className={styles.muted}>{t('ui.country')}</span>
            <bdi>{regionName(s.compliance.country, locale)}</bdi>
          </p>
        ) : null}
        {s.compliance.vatRegistered === null ? null : (
          <p className={styles.line}>
            <span className={styles.muted}>{t('ui.vatRegistered')}</span>
            <span>{t(s.compliance.vatRegistered ? 'ui.yes' : 'ui.no')}</span>
          </p>
        )}
        {s.compliance.eInvoicingMode ? (
          <p className={styles.line}>
            <span className={styles.muted}>{t('ui.eInvoicing')}</span>
            <bdi>{t.has(`ui.mode.${s.compliance.eInvoicingMode}`) ? t(`ui.mode.${s.compliance.eInvoicingMode}`) : t('ui.unknownLabel')}</bdi>
          </p>
        ) : null}
      </Card>
      <p className={styles.muted}>
        {t('ui.counts')}: {list(Object.entries(s.counts).filter(([, n]) => n > 0).map(([k, n]) => `${say(`oa.kind.${k}`)} ${n}`))}
      </p>
      <ul className={styles.rows}>
        {s.items.length === 0 ? <li className={styles.muted}>{t('ui.noItems')}</li> : null}
        {s.items.map((it) => (
          <li key={`${it.kind}:${it.id}`}>
            <article className={styles.item}>
              <h3>
                {itemName(it) ? <><bdi className={styles.name}>{itemName(it)}</bdi> </> : null}<span className={styles.muted}>({say(it.kindKey)})</span>
                {needsId(it) ? <><span className={styles.muted}> {t('ui.itemId')}: </span><bdi dir="ltr" className={styles.itemId}>{it.id}</bdi></> : null}
              </h3>
              {it.details ? detail(it.details) : null}
            </article>
          </li>
        ))}
      </ul>
      {s.moreItems > 0 ? <Alert tone="warning" title={t('ui.more', { count: s.moreItems })} /> : null}
      <p className={styles.muted}>
        {say(s.notShownNoticeKey)} {list(s.notShown.map((n) => say(n.labelKey)))}.
      </p>
    </>
  );

  const lines = (title: string, rows: ReadonlyArray<QuoteLine>, tot: Totals) => (
    <Card as="article" className={styles.priceCard} aria-label={title}>
      <h3 className={styles.subTitle}>{title}</h3>
      <ul>
        {rows.map((r) => (
          <li key={r.id} className={styles.line}>
            <span className={styles.name}>
              {say(r.labelKey, Object.fromEntries(Object.entries(r.params).map(([k, v]) => [k, isolate(v)])))} <span className={styles.muted}>{t('ui.quantity', { count: r.quantity })}</span>
            </span>
            {money(r.total)}
          </li>
        ))}
        <li className={`${styles.line} ${styles.sum}`}><span>{t('ui.subtotal')}</span>{money(tot.subtotal)}</li>
        <li className={`${styles.line} ${styles.sum}`}><span>{t('ui.vat', { rate: percentText(tot.taxRateBp) })}</span>{money(tot.tax)}</li>
        <li className={`${styles.line} ${styles.total}`}><span>{t('ui.total')}</span>{money(tot.total)}</li>
      </ul>
    </Card>
  );
  const cost = (s: CostSection) => (
    <>
      <Alert tone="warning" title={say(s.noticeKey)}>
        {s.notes.map((n) => (
          <p key={n} className={styles.muted}>{say(n)}</p>
        ))}
      </Alert>
      {lines(t('ui.recurring'), s.lines.recurring, s.totals.recurring)}
      {lines(t('ui.oneOff'), s.lines.one_off, s.totals.one_off)}
      {s.unpriced.length > 0 ? (
        <ul className={styles.rows}>
          {s.unpriced.map((u, i) => (
            <li key={i}>{t('ui.unpricedItem', { ref: isolate(u.requirement) })}</li>
          ))}
        </ul>
      ) : null}
      <p className={styles.muted}>
        {t('ui.validUntil')}: <bdi>{when(s.validUntil)}</bdi>
      </p>
    </>
  );
  // Our own open parts have a sentence of their own; anything else shows its kind and reference, so no gap is hidden.
  const gapName = (ref: string) => (/^[a-z_]+\.[a-z_]+$/.test(ref) && t.has(`gap.item.${ref}`) ? t(`gap.item.${ref}`) : null);
  const gaps = (s: GapsSection) => (
    <>
      <p className={styles.text}>{t('ui.gapCounts', s.counts)}</p>
      {s.noneKey ? <p className={styles.muted}>{say(s.noneKey)}</p> : null}
      <ul className={styles.rows}>
        {s.items.map((g, i) => (
          <li key={i}>
            <Badge tone={g.status === 'uncovered' ? 'danger' : 'warning'} icon={<Icon name={g.status === 'uncovered' ? 'statusStopped' : 'warning'} />}>{say(g.statusKey)}</Badge> {gapName(g.ref) ?? <>{say(g.kindKey)}: <bdi>{g.ref}</bdi>{g.cut ? ` ${t('ui.cut')}` : ''}</>}
          </li>
        ))}
      </ul>
      {s.moreItems > 0 ? <Alert tone="warning" title={t('ui.more', { count: s.moreItems })} /> : null}
    </>
  );
  const simulation = (s: SimulationSection) => (
    <>
      <p className={styles.text}>{say(s.introKey)}</p>
      <ul className={styles.rows}>
        {s.checks.map((c) => (
          <li key={c.key}>{say(c.labelKey)}</li>
        ))}
      </ul>
      <p className={styles.muted}>{say(s.noticeKey)}</p>
    </>
  );

  return (
    <section aria-labelledby="oa-title" className={styles.page}>
      <header className={styles.header}>
        <h1 id="oa-title" className={styles.title}>{say(view.titleKey)}</h1>
        <p className={styles.muted}>{say(view.introKey)}</p>
        <p className={styles.badges}>
          <Badge tone="neutral">{say(view.state.labelKey)}</Badge> <Badge tone="neutral">{say(view.buildStateKey)}</Badge>
        </p>
      </header>
      <div className={styles.layout}>
      <div className={styles.doc}>
      {origins}
      {view.sections.map((s) => (
        <section key={s.id} aria-labelledby={`oa-${s.id}`} className={styles.section}>
          <h2 id={`oa-${s.id}`} className={styles.sectionTitle}>{say(s.labelKey)}</h2>
          {s.id === 'summary' ? summary(s) : s.id === 'cost' ? ('plannedKey' in s ? <p className={styles.text}>{say(s.plannedKey)}</p> : cost(s)) : s.id === 'gaps' ? gaps(s) : simulation(s)}
        </section>
      ))}
      </div>
      <section aria-labelledby="oa-decide" className={styles.decide}>
        <h2 id="oa-decide" className={styles.sectionTitle}>{t('ui.actions')}</h2>
        {block ? (
          <Alert tone="warning" role="status" title={t('buildBlock.title')}>
            <p>
              {!KNOWN_BUILD_BLOCK_CODES.includes(block.code)
                ? t('ui.unknownLabel')
                : block.items.length === 1 && !block.partial
                  ? t(`buildBlock.${block.code}`, { item: itemText(block.items[0] ?? '') })
                  : t(`buildBlock.${block.code}Some`)}
            </p>
            {KNOWN_BUILD_BLOCK_CODES.includes(block.code) && block.partial ? <p className={styles.muted}>{t('buildBlock.partial')}</p> : null}
            {KNOWN_BUILD_BLOCK_CODES.includes(block.code) && block.items.length > 0 ? (
              <>
                <p className={styles.muted}>{t('buildBlock.itemsHeading')}</p>
                <ul className={styles.list}>
                  {block.items.map((id) => (
                    <li key={id}>{itemParts(id).kind ? `${itemParts(id).kind}: ` : ''}<bdi dir="ltr" className={styles.itemId}>{itemParts(id).ref}</bdi></li>
                  ))}
                </ul>
              </>
            ) : null}
          </Alert>
        ) : null}
        {view.blockers.length > 0 && status.kind !== 'done' && !next ? (
          <Alert tone="warning" title={t('ui.blockers')}>
            <ul className={styles.list}>
              {view.blockers.map((b) => (
                <li key={b.key}>{say(b.labelKey)}</li>
              ))}
            </ul>
          </Alert>
        ) : null}
        <p className={styles.muted}>{next ? null : `${say(view.stepUpNoticeKey)} `}{say(view.evidenceNoticeKey)} {say(view.commitNoticeKey)}</p>
        {stale ? <Alert tone="danger" title={t('error.OA-006')} /> : null}
        {opt?.allowed && !stale ? null : refused}
        {next ? (
          <>
            <Alert tone="success" role="status" title={say(view.state.labelKey)} />
            {next}
          </>
        ) : status.kind === 'done' ? (
          <Alert tone="success" title={t('ui.done')} />
        ) : (
          <>
            <div className={styles.actions} role="group" aria-label={t('ui.actions')}>
              {view.decisions.map((d) => (
                <Button
                  key={d.key}
                  variant={d.key === 'approve' ? 'primary' : d.key === 'reject' ? 'danger' : 'secondary'}
                  disabled={!d.allowed || stale || sending}
                  aria-pressed={choice === d.key}
                  onClick={() => pickChoice(d.key)}
                >
                  {say(d.labelKey)}
                </Button>
              ))}
            </div>
            {opt && opt.allowed && !stale ? (
              <div className={styles.form}>
                <Select label={t('ui.reason')} disabled={sending} value={form?.reason ?? ''} onChange={(e) => patch({ reason: e.target.value })}>
                  <option value="">{t('ui.reasonPick')}</option>
                  {opt.reasons.map((r) => (
                    <option key={r.value} value={r.value}>{say(r.labelKey)}</option>
                  ))}
                </Select>
                <TextField
                  id={noteId}
                  disabled={sending}
                  label={t('ui.note')}
                  hint={t('ui.noteHint', { limit: view.noteLimit })}
                  maxLength={view.noteLimit}
                  value={form?.note ?? ''}
                  onChange={(e) => patch({ note: e.target.value })}
                />
                {opt.key === 'approve' ? (
                  <fieldset disabled={sending}>
                    <legend>{t('ui.confirmHeading')}</legend>
                    {view.confirmations.map((c) => (
                      <Checkbox
                        key={c.key}
                        label={say(c.labelKey)}
                        checked={form?.confirmed.includes(c.key) ?? false}
                        onChange={(e) => patch({ confirmed: e.target.checked ? [...(form?.confirmed ?? []), c.key] : (form?.confirmed ?? []).filter((k) => k !== c.key) })}
                      />
                    ))}
                  </fieldset>
                ) : null}
                {stepUp}
                {refused}
                <Button disabled={!ready} loading={status.kind === 'sending'} onClick={send}>
                  {t('ui.submit', { decision: say(opt.labelKey) })}
                </Button>
              </div>
            ) : null}
          </>
        )}
      </section>
      </div>
    </section>
  );
}

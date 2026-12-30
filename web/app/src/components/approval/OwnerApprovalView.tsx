'use client';

import Link from 'next/link';
import { useContext, useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Badge, Button, Card, Checkbox, Icon, Select, TextField, VisuallyHidden } from '../../ui';
import { joinList, regionName } from '../../blueprint/format';
import { ORIGIN_STATUSES, type Origins } from '../../blueprint/origins';
import { messagePath, percentText } from '../../approval/labels';
import { KNOWN_BUILD_BLOCK_CODES, parseBuildBlock } from '../../approval/buildBlock';
import { gapLines, type GapLine } from '../../approval/gapLines';
import { buildRequest, emptyForm, formKey, nextStatus, submitDecision, type Form, type Status } from '../../approval/decide';
import type {
  ApprovalPort, CostSection, Detail, DecisionKey, GapsSection, Loc, Money, QuoteLine, ReviewModel, SimulationSection, SummarySection, Totals,
} from '../../approval/types';
import { PlanOrigins } from '../origins/PlanOrigins';
import { InlineAskContext } from '../shell/inlineAsk';
import styles from './Approval.module.css';

type Translate = (key: string, values?: Record<string, string | number>) => string;
const isolate = (v: string): string => `\u2068${v}\u2069`; // keep untrusted text from reordering what is around it

type Props = {
  view: ReviewModel;
  port: ApprovalPort;
  initialChoice?: DecisionKey | null;
  /** Where each line came from; null when the host could not say, absent when it has no such list. */
  origins?: Origins | null;
  /** What the owner can do now with a plan that cannot go live yet, said right after that sentence. */
  draftNote?: string;
  /** What the plan lacks for the owner's kind of business: read after the summary and before the decision. */
  beforePlan?: ReactNode;
  /** What the host says about its list of covered items. */
  coverageNote?: string;
  /** What proves the owner is present, shown just above the send button (a code is short-lived). */
  stepUp?: ReactNode;
  /** What the owner can do next on an approved plan, in place of the decision. */
  approved?: ReactNode;
};

/** The part of the page each confirmation is about. */
const READ: Record<string, string> = { summary: 'summary', quote: 'cost', gaps: 'gaps' };
/** The longest part last, so price and gaps are not below it. */
const LEGAL_KINDS: ReadonlySet<string> = new Set(['compliance', 'vat', 'payroll', 'wps'].map((k) => `oa.gap.kind.${k}`)); // RIGID_KINDS in services/discovery/gap_kinds.py
const ORDER = ['cost', 'gaps', 'simulation', 'summary'];
/** Two decisions close this version of the plan: only another version can be approved after them. */
const CLOSES = { reject: 'rejected', request_changes: 'changes_requested' } as const;
const ABOUT_CODE = ['code_missing', 'step_up_failed', 'step_up_locked'];
/** How many missing parts the summary names; the rest is counted there and listed below. */
const NAMED = 4;

/**
 * Owner approval screen (WEB-027) over the DSC-009 view model. Port-based: decisions leave through `port` only, no
 * network here. All customer- or document-derived text is a React text child (never HTML); sentences are label keys.
 * Order: what is being approved, what it lacks (`beforePlan`), the decision, then the whole plan. Every item is named; a
 * part that folds opens when the owner picks Approve, so all of it is on the page while the three confirmations are given (OA-017).
 * Under Approve stand the ticks, one sentence on what the approval covers, the code and Send. What the page leaves out, in full,
 * and the optional note fold under that sentence, so both can be read and filled in before Send.
 * Not wired to the live host until Q-544 and Q-505 are settled.
 */
export function OwnerApprovalView(props: Props) {
  const v = props.view;
  // The form and its status belong to one review: a different tenant, Blueprint or digest remounts the screen, so a
  // status, a pending call's result or a choice from the earlier review can never show on the new one.
  return <ApprovalScreen key={JSON.stringify([v.tenantId, v.blueprintId, v.blueprintDigest, v.quoteDigest])} {...props} />;
}

function ApprovalScreen({ view, port, initialChoice = null, origins, draftNote, beforePlan, coverageNote, stepUp, approved }: Props) {
  const locale = useLocale();
  const t = useTranslations('ownerApproval') as unknown as Translate & { has: (k: string) => boolean };
  const to = useTranslations('planOrigins');
  const tb = useTranslations('practice.build');
  const say = (key: string, values?: Record<string, string | number>) => {
    const p = messagePath(key);
    return t.has(p) ? t(p, values) : t('ui.unknownLabel');
  };
  const loc = (l: Loc) => (locale === 'ar' ? l.ar || l.en : l.en || l.ar) + (l.cut ? ` ${t('ui.cut')}` : '');
  const list = (items: ReadonlyArray<string>) => joinList(items, locale);
  /** Names with a number each: in Arabic a comma reads better between them than the word "and" on every one. */
  const tally = (items: ReadonlyArray<string>) => (locale === 'ar' ? items.join('، ') : list(items));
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
  // The host's own state first; until it arrives, what this owner has just sent and the host has recorded.
  const recorded = status.kind === 'done' && choice && choice !== 'approve' ? CLOSES[choice] : null;
  const settled = Object.values(CLOSES).find((s) => s === view.state.value) ?? recorded;
  const isApproved = !settled && view.state.value === 'approved';
  const undecided = !settled && !isApproved;
  const mine = status.kind === 'done' || view.blockers.some((b) => b.key === 'already_decided');
  const mayDecide = status.kind !== 'done' && view.decisions.some((d) => d.allowed);
  const canDraft = !!draftNote && undecided && !stale && status.kind !== 'done' && view.decisions.some((d) => d.key === 'approve' && d.allowed);
  const closed = settled !== null && !mayDecide;
  const next = isApproved && !mayDecide ? approved : null; // a second owner may still decide on an approved plan
  const [sent, setSent] = useState<DecisionKey | null>(null); // the choice on the form may move on after a refusal
  // The send button goes away with the form, so focus moves to the heading above what happened. Only after a decision made
  // here; and the host's own "approved" takes it from there unless the owner has already moved on.
  const result = useRef<HTMLHeadingElement>(null);
  const outcome = status.kind === 'done' ? (next ? 'approved' : 'done') : stale ? 'stale' : null;
  useEffect(() => {
    const lost = !document.activeElement || document.activeElement === document.body;
    if (outcome === 'approved' ? lost : outcome) result.current?.focus();
  }, [outcome]);
  // A refused send leaves the focus nowhere, because the button was off while sending: put it on the reason, or on the
  // title when the page now shows a decision made elsewhere.
  const refusal = useRef<HTMLDivElement>(null);
  const sendButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (status.kind !== 'error') return;
    const now = document.activeElement;
    if (!now || now === document.body || now === sendButton.current) (refusal.current ?? result.current)?.focus();
  }, [status, view.state.value]);
  const ready = !!form && buildRequest(view, form) !== null && !sending && !stale;
  // Beside the send button while the form is open, where the owner is looking; otherwise at the top of the section.
  const refused = status.kind === 'error' ? <Alert ref={refusal} id="oa-refused" tabIndex={-1} tone="danger" title={status.message?.[locale === 'ar' ? 'ar' : 'en'] ?? (t.has(`error.${status.code}`) ? t(`error.${status.code}`) : t('error.generic'))}>
    {status.question ? <p><Link href="/chat/" className={styles.jump}>{t('live.toChat')}</Link></p> : null}
  </Alert> : null;
  // The form opens under the choice, on a phone mostly out of sight: it comes in from its top, also when the page opens on
  // a choice. The focus goes to the first thing to do in it only when the owner chose.
  const formBox = useRef<HTMLDivElement>(null);
  const [picks, setPicks] = useState(0);
  useEffect(() => {
    const box = formBox.current;
    if (!choice || !box) return;
    if (picks > 0) box.querySelector<HTMLElement>('input, select')?.focus({ preventScroll: true });
    const { top, bottom } = box.getBoundingClientRect();
    if (top > window.innerHeight - 128 || bottom > window.innerHeight) box.scrollIntoView({ block: 'start' });
  }, [choice, picks]);
  const patch = (p: Partial<Form>) => form && setStored({ ...form, ...p });

  const [opened, setOpened] = useState(initialChoice === 'approve');
  // A second tap on the same choice keeps what is filled in and only brings the owner back to the form.
  const pickChoice = (d: DecisionKey) => {
    if (d !== choice) setStored(emptyForm(view, d));
    setPicks((n) => n + 1);
    if (d === 'approve') setOpened(true);
  };
  const send = async () => {
    if (!form || !ready) return;
    setStatus({ kind: 'sending' });
    setSent(form.decision);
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
  /** Behind a part that is only a sample: the same mark as in the build list of the practice company. */
  const sample = (kind: string, id: string) => (kind === 'component' && view.samples?.includes(id) ? ` ${tb('sample')}` : '');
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
      {Object.entries(d).filter(([k, v]) => k !== 'order' && v !== null && !(k === 'escalateToRole' && v === d.approverRole) /* nobody else is asked then */ && !(Array.isArray(v) && v.length === 0)).map(([k, v]) => (
        <li key={k}>
          {t.has(`detail.${k}`) ? <span className={styles.muted}>{t(`detail.${k}`)}: </span> : null}
          {detailValue(v, k)}
        </li>
      ))}
    </ul>
  );
  // "Customer: see and export" on one line; anything a permission says beyond that is shown in full, never dropped
  const permission = (p: Detail) =>
    Object.keys(p).every((k) => k === 'entity' || k === 'actions') && typeof p.entity === 'string' && Array.isArray(p.actions)
      ? <><bdi>{plain('entity', p.entity)}</bdi>: {detailValue(p.actions, 'actions')}</>
      : detail(p);
  const detailValue = (v: Detail[string], k: string): React.ReactNode => {
    if (typeof v === 'boolean') return t(v ? 'ui.yes' : 'ui.no');
    if (v === null) return null;
    if (k === 'conditions' && Array.isArray(v)) {
      return <ul className={styles.detail}>{v.map((x, i) => <li key={i}>{typeof x === 'object' && x !== null ? condition(x as Detail) : String(x)}</li>)}</ul>;
    }
    if (k === 'permissions' && Array.isArray(v)) {
      return <ul className={styles.detail}>{v.map((x, i) => <li key={i}>{typeof x === 'object' && x !== null ? permission(x as Detail) : String(x)}</li>)}</ul>;
    }
    if (Array.isArray(v)) {
      // Steps in the order they happen: a plan numbers them, but may list them in another order.
      if (k === 'steps') v = [...v].sort((a, b) => Number((a as Detail).order) - Number((b as Detail).order));
      return v.every((x) => typeof x !== 'object' && x !== null)
        ? <bdi>{new Intl.ListFormat(locale, { style: 'long', type: 'conjunction' }).format(v.map((x) => plain(k, String(x))))}</bdi>
        : v.map((x, i) => (typeof x === 'object' && x !== null ? detail(x as Detail, `${k}${i}`) : <bdi key={`${k}${i}`}>{String(x)}</bdi>));
    }
    if (typeof v === 'object') return detail(v as Detail, k);
    return <bdi>{plain(k, String(v))}</bdi>;
  };

  const itemTitle = (it: { kind: string; id: string; labels: Loc }) => (
    <>
      {itemName(it) ? <bdi className={styles.name}>{itemName(it)}</bdi> : null}
      {needsId(it) ? <><span className={styles.muted}> {t('ui.itemId')}: </span><bdi dir="ltr" className={styles.itemId}>{it.id}</bdi></> : null}
      {sample(it.kind, it.id)}
    </>
  );
  const notListed = (s: SummarySection) => <p className={styles.muted}>{say(s.notShownNoticeKey)} {list(s.notShown.map((n) => say(n.labelKey)))}.</p>;
  const kindName = (kind: string) => (t.has(`kinds.${kind}`) ? t(`kinds.${kind}`) : say(`oa.kind.${kind}`));

  /** E-invoicing is off only until the plan has its VAT number. */
  const waitsForNumber = (s: SummarySection) =>
    s.compliance.eInvoicingMode === 'none' && view.sections.some((x) => x.id === 'gaps' && x.items.some((g) => g.ref === 'vat.number'));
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
            <bdi>{waitsForNumber(s) ? t('ui.mode.waits') : t.has(`ui.mode.${s.compliance.eInvoicingMode}`) ? t(`ui.mode.${s.compliance.eInvoicingMode}`) : t('ui.unknownLabel')}</bdi>
          </p>
        ) : null}
      </Card>
      {s.items.length === 0 ? <p className={styles.muted}>{t('ui.noItems')}</p> : null}
      {[...new Set(s.items.map((it) => it.kind))].map((kind) => {
        const items = s.items.filter((it) => it.kind === kind);
        const plainItems = items.filter((it) => !it.details);
        return (
          <section key={kind} aria-labelledby={`oa-kind-${kind}`} className={styles.group}>
            <h3 id={`oa-kind-${kind}`} tabIndex={-1} className={styles.subTitle}>
              {kindName(kind)} <span className={styles.count}>{s.counts[kind] ?? items.length}</span>
            </h3>
            {plainItems.length > 0 ? <ul role="list" className={styles.names}>{plainItems.map((it) => <li key={it.id}>{itemTitle(it)}</li>)}</ul> : null}
            {items.length > plainItems.length ? (
              <ul role="list" className={styles.rows}>
                {items.map((it) => it.details ? (
                  <li key={it.id}>
                    <details className={styles.fold} open={(opened && undecided) || kind === 'approval'}>
                      <summary>{itemTitle(it)}</summary>
                      {detail(it.details)}
                    </details>
                  </li>
                ) : null)}
              </ul>
            ) : null}
          </section>
        );
      })}
      {s.moreItems > 0 ? <Alert tone="warning" title={t('ui.more', { count: s.moreItems })} /> : null}
      {notListed(s)}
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
  const validUntil = (s: CostSection) => <p className={styles.muted}>{t('ui.validUntil')}: <bdi>{when(s.validUntil)}</bdi></p>;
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
            <li key={i}>{t('ui.unpricedItem', { ref: unpricedName(u.requirement) })}</li>
          ))}
        </ul>
      ) : null}
      {validUntil(s)}
    </>
  );
  // A gap's reference is an internal key and is never shown. A part is called by our words for it, else by its kind with
  // the plan's own name where it has one, so no gap is hidden. A report's reference is its bare id.
  const gapWords = (path: string, kind: string, ref: string) => {
    const key = kind === 'report' ? `report.${ref}` : ref;
    return /^[a-z_]+\.[a-z0-9_]+$/.test(key) && t.has(`${path}.${key}`) ? t(`${path}.${key}`) : null;
  };
  const inWords = (kind: string, ref: string) => {
    const it = planItems.find((x) => x.kind === kind && x.id === ref);
    const own = it ? itemName(it) : kind === 'component' ? ours('module', ref) : '';
    return (own ? `${say(`oa.gap.kind.${kind}`)}: ${isolate(own)}` : say(`oa.gap.kind.${kind}`)) + sample(kind, ref);
  };
  const gapKind = (g: GapsSection['items'][number]) => g.kindKey.slice('oa.gap.kind.'.length);
  const gapRow = ([g, ...same]: GapLine) => {
    const short = gapWords('gap.short', gapKind(g), g.ref);
    const sentence = g.status !== 'partial' ? gapWords('gap.item', gapKind(g), g.ref) : g.status === 'partial' && short ? t('gap.partly', { name: short }) : null;
    return <>{sentence ?? inWords(gapKind(g), g.ref)}{same.length > 0 ? <span className={styles.muted}> {t('gap.both')}</span> : null}</>;
  };
  const gapCounts = (s: GapsSection) => {
    const { counts } = gapLines(s, planItems);
    return t(counts.not_analysed ? 'ui.gapCountsUnchecked' : 'ui.gapCounts', counts);
  };
  /** A requirement id is `kind:ref`, both internal. */
  const unpricedName = (id: string) => {
    const at = id.indexOf(':');
    const kind = at > 0 ? id.slice(0, at) : 'other';
    const ref = id.slice(at + 1);
    return gapWords('gap.short', kind, ref) ?? inWords(kind, ref);
  };
  // The view's own sentence invites a decision on the draft, so an approved plan gets it without that part.
  const notLive = (s: GapsSection, short: boolean) =>
    !s.blocksProductionKey ? null : short && s.blocksProductionKey === 'oa.gaps.blocks_production' ? t('gaps.blocks_production_short') : say(s.blocksProductionKey);
  /** What keeps the plan from going live, by name. A part that is only partly covered counts when it is a legal one
   *  (`_blocks_row` in services/discovery/owner_approval/sections.py), or when nothing else does. */
  const missing = (s: GapsSection) => {
    const items = gapLines(s, planItems).lines.map(([g]) => g); // rows joined in one line stand the same
    const open = items.filter((g) => g.status !== 'partial' || LEGAL_KINDS.has(g.kindKey));
    const rows = open.length > 0 ? open : items;
    if (!s.blocksProductionKey || rows.length === 0) return null;
    const names = rows.slice(0, NAMED).map((g) => gapWords('gap.short', gapKind(g), g.ref) ?? inWords(gapKind(g), g.ref));
    const more = rows.length - names.length + s.moreItems;
    return t('glance.needs', { items: more > 0 ? tally([...names, t('glance.others', { count: more })]) : list(names) });
  };
  const gaps = (s: GapsSection) => (
    <>
      {s.blocksProductionKey ? <Alert tone="warning" role="note" title={notLive(s, !undecided)}>{canDraft ? <p>{draftNote}</p> : null}</Alert> : null}
      {coverageNote ? <p className={styles.text}>{coverageNote}</p> : null}
      <p className={styles.text}>{gapCounts(s)}</p>
      {s.noneKey ? <p className={styles.muted}>{say(s.noneKey)}</p> : null}
      <ul className={styles.rows}>
        {gapLines(s, planItems).lines.map((line, i) => (
          <li key={i}>
            <Badge tone={line[0].status === 'uncovered' ? 'danger' : 'warning'} icon={<Icon name={line[0].status === 'uncovered' ? 'statusStopped' : 'warning'} />}>{say(line[0].statusKey)}</Badge> {gapRow(line)}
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

  const priced = (s: CostSection) => (
    <>
      {(['recurring', 'one_off'] as const).filter((k) => s.lines[k].length > 0).map((k) => (
        <p key={k} className={styles.line}><span>{t(k === 'recurring' ? 'ui.recurring' : 'ui.oneOff')}</span>{money(s.totals[k].total)}</p>
      ))}
      {s.unpriced.map((u, i) => <p key={i}>{t('ui.unpricedItem', { ref: unpricedName(u.requirement) })}</p>)}
      <p className={styles.muted}>{[s.noticeKey, ...s.notes].map((k) => say(k)).join(' ')}</p>
      {validUntil(s)}
    </>
  );
  /** One part of the plan in a line or two: what the owner should know of it before deciding. */
  const inShort = (s: ReviewModel['sections'][number]) =>
    s.id === 'summary' ? tally(Object.entries(s.counts).filter(([, n]) => n > 0).map(([k, n]) => `${kindName(k)} ${n}`))
      : s.id === 'cost' ? ('plannedKey' in s ? <>{say(s.plannedKey)}{inDirhams}</> : priced(s))
      : s.id === 'simulation' ? <>{say(s.introKey)}{practiceOnly}<p className={styles.muted}>{say(s.noticeKey)}</p></>
      : <>{gapCounts(s)}{[notLive(s, true), s.blocksProductionKey && canDraft ? draftNote : null, missing(s), coverageNote].map((x) => (x ? <p key={x} className={styles.muted}>{x}</p> : null))}</>;
  const whole = view.sections.find((s): s is SummarySection => s.id === 'summary');
  const company = whole?.company;
  // The one planned price is in dirhams wherever the company is: said, never converted.
  const country = whole?.compliance.country ?? '';
  const inDirhams = /^[A-Z]{2}$/.test(country) && country !== 'AE' ? <p className={styles.muted}>{t('ui.priceInDirhams')}</p> : null;
  // The test month runs in the practice copy: it adds nothing to what the plan lacks for going live.
  const lacking = view.sections.some((s) => s.id === 'gaps' && s.blocksProductionKey);
  const practiceOnly = lacking ? <p className={styles.muted}>{t('ui.practiceOnly')}</p> : null;

  const parts = [...view.sections].sort((a, b) => ORDER.indexOf(a.id) - ORDER.indexOf(b.id));
  const assumed = origins?.rows.filter((r) => r.status === 'assumed').length ?? 0;
  const aboutOrigins = [assumed > 0 && t('glance.assumedMeans'), assumed > 0 && undecided && to('approving'), origins?.canCorrect && undecided && to('correct')].filter(Boolean).join(' ');
  const originCounts = ORIGIN_STATUSES.map((k) => [k, origins?.rows.filter((r) => r.status === k).length ?? 0] as const);
  const glance = (
    <Card as="section" aria-labelledby="oa-glance" className={styles.glance}>
      <h2 id="oa-glance" className={styles.sectionTitle}>{t(settled ? 'ui.glanceDecided' : !isApproved ? 'ui.glance' : mine ? 'ui.glanceApproved' : 'ui.glanceOther')}</h2>
      <dl>
        {company ? <div><dt>{say(company.legalNameKey)}</dt><dd><bdi className={styles.name}>{loc(company.legalName)}</bdi></dd></div> : null}
        {origins === undefined ? null : (
          <div>
            <dt><a href="#oa-origins">{to('title')}</a></dt>
            <dd>
              {origins === null ? to('unavailable') : tally(originCounts.filter(([, n]) => n > 0).map(([k, n]) => t(`glance.${k}`, { count: n })))}
              {aboutOrigins ? <p className={styles.muted}>{aboutOrigins}</p> : null}
            </dd>
          </div>
        )}
        {parts.map((s) => (
          <div key={s.id}><dt><a href={`#oa-${s.id}`}>{say(s.labelKey)}</a></dt><dd>{inShort(s)}</dd></div>
        ))}
      </dl>
    </Card>
  );
  const back = next || !mayDecide ? null : <p><a href="#oa-decide" className={styles.jump}>{t('ui.toDecision')}</a></p>;
  const deciding = opt && opt.allowed && !stale && !next && status.kind !== 'done' ? opt : null;
  const onlyReason = deciding?.reasons.length === 1 ? deciding.reasons[0] : null;
  const approving = deciding?.key === 'approve';
  // The phone's "Ask Seshna" bar would lie over the ticks and Send: it is away while the form is open.
  const coverBar = useContext(InlineAskContext);
  const formOpen = deciding !== null;
  useEffect(() => {
    coverBar(formOpen);
    return () => coverBar(false);
  }, [coverBar, formOpen]);
  const noteNeeded = deciding?.noteRequired ?? false;
  const note = (
    <TextField
      id={noteId}
      disabled={sending}
      required={noteNeeded}
      label={t(noteNeeded ? 'ui.noteNeeded' : 'ui.note')}
      hint={t('ui.noteHint', { limit: view.noteLimit })}
      maxLength={view.noteLimit}
      value={form?.note ?? ''}
      onChange={(e) => patch({ note: e.target.value })}
    />
  );
  const blocked = block ? (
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
  ) : null;
  // A refusal stays when the page, read again, has nothing left to decide and shows another outcome than the one sent.
  // A word about the code does not: there is nothing left to send one for.
  const overtaken =
    status.kind === 'error' && sent && view.state.value !== (sent === 'approve' ? 'approved' : CLOSES[sent]) && !ABOUT_CODE.includes(status.code) ? refused : null;
  const inChat = origins?.canCorrect ?? false;
  /** What to do next, in place of the decision, as on an approved plan. The title above says what was decided. */
  const afterwards = settled && closed ? (
    <Card as="section" aria-labelledby="oa-decide" className={styles.next}>
      <h2 id="oa-decide" className={styles.sectionTitle}>{t('after.title')}</h2>
      {blocked}
      <p>{t(inChat ? 'after.nextChat' : 'after.next')}</p>
      {inChat ? <p><Link href="/chat/" className={styles.jump}>{t('live.toChat')}</Link></p> : null}
    </Card>
  ) : null;

  return (
    <section aria-labelledby="oa-title" className={beforePlan ? `${styles.page} ${styles.stacked}` : styles.page}>
      <header className={styles.header}>
        <h1 id="oa-title" ref={next || closed ? result : undefined} tabIndex={-1} className={styles.title}>{settled ? t(`after.${settled}`) : isApproved ? t('ui.approvedTitle') : say(view.titleKey)}</h1>
        <p className={styles.muted}>{settled ? t('after.means') : isApproved ? `${say(view.evidenceNoticeKey)} ${say(view.commitNoticeKey)}` : say(view.introKey)}</p>
        {settled ? null : (
          <p className={styles.badges}>
            {isApproved ? null : <><Badge tone="neutral">{say(view.state.labelKey)}</Badge> </>}
            <Badge tone={isApproved ? 'success' : 'neutral'} icon={isApproved ? <Icon name="statusDone" /> : undefined}>{isApproved && !mine && view.buildStateKey === 'oa.build.owner_approved' ? t('ui.approvedByOther') : say(view.buildStateKey)}</Badge>
          </p>
        )}
        {back ? <div className={styles.toDecision}>{back}</div> : null}
      </header>
      {next || closed ? overtaken : null}
      {next ? <>{blocked}{next}</> : afterwards}
      {next || closed ? <>{glance}{beforePlan}</> : (
      <div className={styles.top}>
      {glance}
      {beforePlan}
      <section aria-labelledby="oa-decide" className={styles.decide}>
        <div className={styles.choose}>
        <h2 id="oa-decide" ref={result} tabIndex={-1} className={styles.sectionTitle}>{t(status.kind === 'done' ? 'ui.done' : 'ui.actions')}</h2>
        {blocked}
        {view.blockers.length > 0 && status.kind !== 'done' ? (
          <Alert tone="warning" title={t('ui.blockers')}>
            <ul className={styles.list}>
              {view.blockers.map((b) => (
                <li key={b.key}>{say(b.labelKey)}</li>
              ))}
            </ul>
          </Alert>
        ) : null}
        {status.kind === 'done' ? null : <p className={styles.muted}>{say(view.stepUpNoticeKey)}{isApproved ? null : ` ${say(view.evidenceNoticeKey)} ${say(view.commitNoticeKey)}`}</p>}
        {stale ? <Alert tone="danger" title={t('error.OA-006')} /> : null}
        {deciding ? null : refused}
        {status.kind === 'done' ? null : (
          <div className={styles.actions} role="group" aria-label={t('ui.actions')}>
            {view.decisions.map((d) => (
              <Button
                key={d.key}
                // Once a decision's form is open, its send button is the one main button.
                variant={d.key === 'reject' ? 'dangerQuiet' : d.key === 'approve' && !deciding ? 'primary' : 'secondary'}
                disabled={!d.allowed || stale || sending}
                aria-pressed={choice === d.key}
                onClick={() => pickChoice(d.key)}
              >
                {say(d.labelKey)}
              </Button>
            ))}
          </div>
        )}
        </div>
        {deciding ? (
          <div ref={formBox} className={styles.form}>
            <div className={styles.fields}>
              {approving ? (
                <fieldset disabled={sending}>
                  <legend>{t('ui.confirmHeading')}</legend>
                  {view.confirmations.map((c) => (
                    <Checkbox
                      key={c.key}
                      label={c.key === 'summary' && assumed > 0 ? t('confirm.summaryAssumed', { count: assumed }) : say(c.labelKey)}
                      hint={READ[c.key] ? <a href={`#oa-${READ[c.key]}`} className={styles.jump}>{t('ui.toPart')}<VisuallyHidden>: {t(`section.${READ[c.key]}`)}</VisuallyHidden></a> : undefined}
                      checked={form?.confirmed.includes(c.key) ?? false}
                      onChange={(e) => patch({ confirmed: e.target.checked ? [...(form?.confirmed ?? []), c.key] : (form?.confirmed ?? []).filter((k) => k !== c.key) })}
                    />
                  ))}
                </fieldset>
              ) : null}
              {onlyReason ? <p>{t('ui.reason')}: {say(onlyReason.labelKey)}</p> : (
                <Select label={t('ui.reason')} disabled={sending} value={form?.reason ?? ''} onChange={(e) => patch({ reason: e.target.value })}>
                  <option value="">{t('ui.reasonPick')}</option>
                  {deciding.reasons.map((r) => (
                    <option key={r.value} value={r.value}>{say(r.labelKey)}</option>
                  ))}
                </Select>
              )}
              {approving ? (
                <div className={styles.covers}>
                  <p>{t('ui.covers')}</p>
                  {whole ? <details className={styles.fold}><summary>{t('ui.notListed')}</summary>{notListed(whole)}</details> : null}
                  {noteNeeded ? null : <details className={styles.fold}><summary>{t('ui.addNote')}</summary>{note}</details>}
                </div>
              ) : null}
              {approving && !noteNeeded ? null : note}
            </div>
            <div className={styles.fields}>
              {stepUp}
              {refused}
              <Button ref={sendButton} disabled={!ready} loading={status.kind === 'sending'} onClick={send}>
                {t('ui.submit', { decision: say(deciding.labelKey) })}
              </Button>
            </div>
          </div>
        ) : null}
      </section>
      </div>
      )}
      <div className={styles.doc}>
      {origins === undefined ? null : <div className={styles.part}><PlanOrigins origins={origins} deciding={undecided} headingId="oa-origins" />{back}</div>}
      {parts.map((s) => (
        <div key={s.id} className={styles.part}>
          <section aria-labelledby={`oa-${s.id}`} className={styles.section}>
            <h2 id={`oa-${s.id}`} tabIndex={-1} className={styles.sectionTitle}>{say(s.labelKey)}</h2>
            {s.id === 'summary' ? summary(s) : s.id === 'cost' ? ('plannedKey' in s ? <><p className={styles.text}>{say(s.plannedKey)}</p>{inDirhams}</> : cost(s)) : s.id === 'gaps' ? gaps(s) : <>{simulation(s)}{practiceOnly}</>}
          </section>
          {back}
        </div>
      ))}
      </div>
    </section>
  );
}

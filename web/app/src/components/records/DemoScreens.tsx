'use client';

// WEB-062: the record screens with the signed-in person's rights. In the online judge demo they show the judge's own practice
// company (planData.ts); otherwise the sample records, with this tab's demo records added when the demo is on.
import { useEffect, useMemo, useRef, useState, type MouseEvent, type ReactNode } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { useLocale, useTranslations } from 'next-intl';
import type { Locale } from '../../i18n';
import { formatDate } from '../../lib/format';
import { onlineDemo } from '../../lib/live';
import { openTools } from '../../access/pages';
import { callerOf } from '../../lib/session';
import { toolFor, usable } from '../../records/access';
import { demoData, demoStoreEnabled } from '../../records/demoStore';
import { fixtureData } from '../../records/fixture/rows';
import { buildFormModel } from '../../records/formModel';
import { recordHref } from '../../records/href';
import { pick } from '../../records/labels';
import { forgetVisit, lineOf, listColumns, planView, readPlanRecords, readVisit, saveVisit, visitRules, type PlanAnswer, type PlanRecords, type Visit, type Waiting } from '../../records/planData';
import type { Save } from '../../records/submitAction';
import type { Caller, EntityDef, RecordRow, RecordsData } from '../../records/types';
import { useOpens, useSession } from '../shell/SessionProvider';
import { Alert, Badge, Button, Icon } from '../../ui';
import { ExportDialog } from './ExportDialog';
import { ImportWizard } from './ImportWizard';
import { RecordForm } from './RecordForm';
import { RecordList, RecordListSkeleton } from './RecordList';
import styles from './Records.module.css';

/** Undefined until read: sessionStorage exists only in the browser, and the form takes its values once, on mount. */
function useRecords(tenantId: string | undefined): RecordsData | undefined {
  const demo = demoStoreEnabled();
  const [data, setData] = useState<{ tenantId: string; data: RecordsData }>();
  useEffect(() => {
    if (demo && tenantId) setData({ tenantId, data: demoData(fixtureData, tenantId) });
  }, [demo, tenantId]);
  if (!demo) return fixtureData;
  return data && data.tenantId === tenantId ? data.data : undefined;
}

/** The sample company's screens: `page` is a record id, `new`, `import` or `export`; none is the list. */
function SampleRecords({ entityId, page }: { entityId: string; page?: string }) {
  const t = useTranslations('records.demo');
  const { session, access } = useSession();
  const opens = useOpens();
  const tenantId = session.status === 'ready' ? session.claims.tenantId : undefined;
  const roles = session.status === 'ready' ? session.claims.roles : undefined;
  const all = useRecords(tenantId);
  // Only the tools of pages that open for this person: what is closed is not linked either. Inside, each tool's own rights hold.
  const data = useMemo(() => all && { ...all, tools: openTools(access.plan, roles ?? [], all.tools) }, [all, access.plan, roles]);
  if (session.status !== 'ready' || !data) return page ? null : <RecordListSkeleton />;
  const caller = callerOf(session.claims);
  if (page === 'import') return <ImportWizard data={data} entityId={entityId} caller={caller} />;
  const exports = opens(recordHref(entityId, 'export'));
  if (page === 'export') return <ExportDialog data={exports ? data : { ...data, tools: [] }} entityId={entityId} caller={caller} />;
  return (
    <>
      {demoStoreEnabled() ? <Alert tone="info">{t('note')}</Alert> : null}
      {page ? (
        <RecordForm key={`${tenantId}/${page}`} data={data} entityId={entityId} caller={caller} recordId={page === 'new' ? undefined : page} scope={tenantId} />
      ) : (
        <RecordList data={data} entityId={entityId} caller={caller} exports={exports} />
      )}
    </>
  );
}

/** Every record type of the plan the person may list, with how many there are and how many wait for a person. */
function PlanTypes({ data, caller, period }: { data: RecordsData; caller: Caller; period: PlanRecords['period'] }) {
  const t = useTranslations('records.plan');
  const locale = useLocale() as Locale;
  const day = (d: string) => formatDate(locale, new Date(d), 'latn');
  const types = data.entities.filter((e) => e.kind !== 'child' && usable(toolFor(data.tools, e.id, 'list'), caller));
  const group = (heading: string, id: string, of: ReadonlyArray<EntityDef>) =>
    of.length ? (
      <section aria-labelledby={id} className={styles.typeGroup}>
        <h2 id={id} className={styles.sectionTitle}>{heading}</h2>
        <ul className={styles.types}>
          {of.map((e) => {
            const rows = data.rows[e.id] ?? [];
            const waiting = rows.filter((r) => r.waiting).length;
            return (
              <li key={e.id}>
                <a className={styles.type} href={recordHref(e.id)}>
                  <span className={styles.typeText}>
                    <span className={styles.typeName}>{pick(e.pluralLabels, locale, e.id)}</span>
                    <span className={styles.caption}>{t('count', { count: rows.length })}</span>
                  </span>
                  {waiting ? <Badge tone="warning" icon={<Icon name="statusWaiting" />}>{t('waiting', { count: waiting })}</Badge> : null}
                </a>
              </li>
            );
          })}
        </ul>
      </section>
    ) : null;
  return (
    <div className={styles.screen}>
      <header className={styles.headText}>
        <h1 className={styles.title}>{t('title')}</h1>
        <p className={styles.caption}>{t('intro', { from: day(period[0]), to: day(period[1]) })}</p>
      </header>
      {group(t('masters'), 'types-masters', types.filter((e) => e.kind === 'master'))}
      {group(t('documents'), 'types-documents', types.filter((e) => e.kind !== 'master'))}
    </div>
  );
}

/** The field in which an invoice names its order, which is also that order's type. An invoice may be entered, and paid, before its order is approved. */
const ORDER_OF: Readonly<Record<string, string>> = { sales_invoice: 'sales_order', purchase_invoice: 'purchase_order' };

/** Why the record waits and who approves it, from the plan's own rules. */
function HeldNote({ row, owed }: { row: RecordRow; owed: boolean }) {
  const t = useTranslations('records.plan.held');
  const { reason, approvers } = row.waiting as Waiting;
  return (
    <Alert tone="info" title={t('title')}>
      <p className={styles.body}>{reason.replace(/[.؟!]?$/, '.')} {t('who', { who: approvers.length ? approvers.join(t('then')) : t('anyone') })}</p>
      {owed ? <p className={styles.body}>{t('owed')}</p> : null}
      <a href="/approvals/">{t('go')}</a>
    </Alert>
  );
}

/** The records of the judge's own practice company: all types, one list, or one page of it. Every state says what to do next. */
function PlanScreen({ type, page }: { type?: string; page?: string }) {
  const t = useTranslations('records.plan');
  const busy = useTranslations('practice');
  const tf = useTranslations('records.form');
  const locale = useLocale();
  const router = useRouter();
  const { session } = useSession();
  const [answer, setAnswer] = useState<PlanAnswer | null>(null);
  const [visit, setVisit] = useState<Visit>({});
  const [attempt, setAttempt] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const at = `${type ?? ''}/${page ?? ''}`;
  const last = useRef(at);

  useEffect(() => {
    const abort = new AbortController();
    setAnswer(null);
    void readPlanRecords(abort.signal).then((a) => {
      if (abort.signal.aborted) return;
      if (a.kind === 'ready') setVisit(readVisit(a.data.planDigest));
      if (a.kind === 'signedOut' || a.kind === 'notApproved') forgetVisit();
      if (a.kind === 'signedOut') window.location.replace('/demo/');
      else setAnswer(a);
    });
    return () => abort.abort();
  }, [attempt]);
  // The address changed without loading a page: a screen reader and the keyboard start at the new heading.
  useEffect(() => {
    if (last.current === at) return;
    last.current = at;
    const heading = box.current?.querySelector('h1');
    if (heading) heading.tabIndex = -1;
    heading?.focus({ preventScroll: true });
  }, [at]);
  const plan = answer?.kind === 'ready' ? answer.data : undefined;
  const data = useMemo(() => plan && planView(plan, visit, locale), [plan, visit, locale]);

  const show = (): ReactNode => {
    if (!answer || answer.kind === 'signedOut' || session.status !== 'ready') return <RecordListSkeleton />;
    // A screen in place of the page; it says which kind it is (QA-014).
    const says = (state: 'error' | 'not-found', title: string, alert: ReactNode, back?: ReactNode) => <div className={styles.screen}><span hidden data-page-state={state} />{back}<h1 className={styles.title}>{title}</h1>{alert}</div>;
    if (answer.kind === 'notApproved') return says('error', t('title'), <Alert tone="info" title={t('notApproved.text')}><a href="/approval/">{t('notApproved.link')}</a></Alert>);
    const again = <Button variant="secondary" size="sm" onClick={() => setAttempt((n) => n + 1)}>{t('error.retry')}</Button>;
    if (answer.kind === 'refused') {
      return says('error', t('title'), <Alert tone="warning" title={answer.again ? busy('busy') : t('refused.title')}><p className={styles.body}>{answer.message[locale === 'ar' ? 'ar' : 'en']}</p>{answer.again ? again : <a href="/chat/">{t('refused.link')}</a>}</Alert>);
    }
    if (!plan || !data) {
      return says('error', t('title'), (
        <Alert tone="danger" title={t('error.title')}>
          <p className={styles.body}>{t('error.text')}</p>
          {again}
        </Alert>
      ));
    }
    const caller = callerOf(session.claims);
    if (!type) return <PlanTypes data={data} caller={caller} period={plan.period} />;
    const back = <a className={styles.back} href="/records/"><Icon name="back" />{t('all')}</a>;
    const entity = data.entities.find((e) => e.id === type && e.kind !== 'child');
    if (!entity) return says('not-found', t('title'), <Alert tone="info" title={t('noType')} />, back);
    const roleNames = (ids: ReadonlyArray<string>) => plan.roles.filter((r) => ids.includes(r.id)).map((r) => pick(r.labels, locale, r.id));
    const create = toolFor(data.tools, type, 'create');
    if (!page) {
      const who = roleNames(create?.requires.roles ?? []);
      const none = usable(create, caller) ? t('none') : who.length ? t('noneOther', { who: new Intl.ListFormat(locale, { type: 'conjunction' }).format(who) }) : t('noneNobody');
      return <div className={styles.screen}>{back}<RecordList key={type} data={data} entityId={type} caller={caller} arrange={(c) => listColumns(data, type, c)} noneBody={none} /></div>;
    }
    if (page === 'export') return <ExportDialog data={data} entityId={type} caller={caller} />;
    const toList = <a className={styles.back} href={recordHref(type)}><Icon name="back" />{pick(entity.pluralLabels, locale, type)}</a>;
    if ((page === 'new' || page === 'import') && !usable(create, caller)) return says('error', pick(entity.pluralLabels, locale, type), <Alert tone="info" title={tf('noAccess')} />, toList);
    const save: Save = async (request) => {
      const by = plan.roles.find((r) => caller.roleIds.includes(r.id))?.labels ?? {};
      const done = saveVisit(plan, visit, request, locale, by, new Date().toISOString());
      setVisit(done.visit);
      return done.result;
    };
    if (page === 'import') return <ImportWizard key={type} data={data} entityId={type} caller={caller} save={save} rules={() => visitRules(plan, data.rows[type] ?? [], entity)} note={<Alert tone="info">{t('visit')}</Alert>} />;
    const row = data.rows[type]?.find((r) => r.id === page);
    if (!row && page !== 'new') {
      return says('not-found', pick(entity.labels, locale, type), <Alert tone="info" title={t('noRecord')} />, toList);
    }
    const orders = ORDER_OF[type];
    const order = orders && row?.[orders] ? data.rows[orders]?.find((r) => r.id === row[orders] && r.waiting) : undefined;
    const also = order ? <p className={styles.note}><Icon name="statusWaiting" /><span>{t.rich('orderWaits', { order: () => <bdi dir="ltr">{order.id}</bdi> })}</span></p> : null;
    const line = lineOf(data, type);
    const summed = line && entity.fields.some((f) => f.type === 'money' && f.computed !== undefined);
    const writable = buildFormModel(data, type, caller, locale, row?.id)?.saveAction !== undefined;
    const note = row?.waiting ? <HeldNote row={row} owed={entity.fields.some((f) => f.id === 'outstanding_amount')} />
      : writable ? <Alert tone="info"><p className={styles.body}>{t('visit')} {summed ? t('visitTotals') : null}</p></Alert> : undefined;
    return <RecordForm key={`${type}/${page}/${locale}`} data={data} entityId={type} caller={caller} recordId={row?.id} save={save} note={note} also={also} line={line && !row ? { quantity: line.quantity && pick(line.quantity.labels, locale, line.quantity.id) } : undefined} />;
  };
  /** Links between these pages change the address only, so the records are not fetched again; every other click is the browser's. */
  const follow = (e: MouseEvent) => {
    const href = (e.target as Element).closest('a')?.getAttribute('href');
    if (!href?.startsWith('/records/') || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    router.push(href);
  };
  return <div ref={box} onClick={follow}>{show()}</div>; // the frame says above every page that the data is made up
}

/** `/records/` of the online demo: the type and the record are in the address, `?type=` and `?id=` (records/href.ts). */
export function PlanRecordsPage() {
  const at = useSearchParams();
  return <PlanScreen type={at.get('type') ?? undefined} page={at.get('id') ?? undefined} />;
}

/** The built addresses of the product: `/records/<type>/`, and in it a record, `new`, `import` or `export`. */
export const RecordPageScreen = ({ entityId, page }: { entityId: string; page?: string }) =>
  onlineDemo() ? <PlanScreen type={entityId} page={page} /> : <SampleRecords entityId={entityId} page={page} />;
export const RecordListScreen = ({ entityId }: { entityId: string }) => <RecordPageScreen entityId={entityId} />;
export const RecordFormScreen = ({ entityId, recordId }: { entityId: string; recordId?: string }) => <RecordPageScreen entityId={entityId} page={recordId ?? 'new'} />;

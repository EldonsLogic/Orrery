'use client';

// WEB-033: BOM and work order screens on fixtures. Read only: nothing is submitted, started or posted from here, and
// stock moves are not shown (Stock Entry is component-only). `allowed` is the host's check, never decided here.
import type { ReactNode } from 'react';
import Link from 'next/link';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Card, Table, type BadgeTone } from '../../ui';
import { useOpens } from '../shell/SessionProvider';
import { StatusBadge } from '../records/StatusBadge';
import { dayText, figureText } from '../../reports/format';
import {
  boms, items, manufacturing, operations, workOrders, workstations,
  type Bom, type BomLine, type BomOperation, type JobCard, type Labels, type Material, type WorkOrder, type WorkOrderStatus,
} from './fixture';
import styles from './Manufacturing.module.css';

type Section = 'workOrders' | 'boms';

const TONES: Record<WorkOrderStatus | JobCard['status'], BadgeTone> = {
  draft: 'neutral',
  not_started: 'neutral',
  open: 'neutral',
  in_progress: 'warning',
  completed: 'success',
  stopped: 'danger',
  closed: 'neutral',
  cancelled: 'danger',
};

function useText() {
  const locale = useLocale() as 'ar' | 'en';
  const t = useTranslations('manufacturing');
  const item = (id: string) => items.find((i) => i.id === id);
  return {
    t,
    locale,
    item,
    label: (list: ReadonlyArray<{ id: string; labels: Labels }>, id: string) => list.find((x) => x.id === id)?.labels[locale] ?? id,
    itemName: (id: string) => item(id)?.name[locale] ?? id,
  };
}

/** Tenant data is isolated so it never reorders the text around it. */
const Data = ({ children }: { children: ReactNode }) => <bdi>{children}</bdi>;
const Code = ({ children }: { children: ReactNode }) => <bdi dir="ltr" className={styles.number}>{children}</bdi>;

/** A stored quantity with its item's unit. */
function Quantity({ value, itemId }: { value: string; itemId: string }) {
  const { t, locale, item } = useText();
  const unit = item(itemId)?.unit;
  return (
    <span className={styles.number}>
      <bdi dir="ltr">{figureText(value, locale, 'latn')}</bdi>
      {unit ? <span className={styles.unit}> {t(`unit.${unit}`)}</span> : null}
    </span>
  );
}

function Status({ status }: { status: WorkOrderStatus | JobCard['status'] }) {
  const { t } = useText();
  return <StatusBadge tone={TONES[status]} label={t(`status.${status}`)} />;
}

const bomHref = (id: string) => `/manufacturing/boms/${id}/`;
const orderHref = (id: string) => `/manufacturing/work-orders/${id}/`;

/** Denied and not-found keep a page heading; it never names a record. */
function Blocked({ title, message }: { title: string; message: 'denied' | 'notFound' }) {
  const { t } = useText();
  return (
    <div className={styles.page}>
      <h1 className={styles.title}>{title}</h1>
      <Alert tone="warning"><span hidden data-page-state={message === 'notFound' ? 'not-found' : 'error'} />{t(message)}</Alert>
    </div>
  );
}

const SECTIONS: Record<Section, string> = { workOrders: '/manufacturing/', boms: '/manufacturing/boms/' };

type FrameProps = { section: Section; title: ReactNode; subtitle: ReactNode; record?: boolean; status?: ReactNode; children: ReactNode };

/** `record` pages repeat the sample notice; a list gives it as its subtitle. */
function Frame({ section, title, subtitle, record, status, children }: FrameProps) {
  const { t } = useText();
  const opens = useOpens();
  return (
    <div className={styles.page}>
      <nav aria-label={t('nav.label')} className={styles.tabs}>
        {(Object.keys(SECTIONS) as Section[]).filter((id) => opens(SECTIONS[id])).map((id) => (
          <Link key={id} href={SECTIONS[id]} className={styles.tab} aria-current={id === section ? (record ? 'true' : 'page') : undefined}>
            {t(`nav.${id}`)}
          </Link>
        ))}
      </nav>
      <header className={styles.head}>
        <div className={styles.headLine}>
          <h1 className={styles.title}>{title}</h1>
          {status}
        </div>
        <p className={styles.muted}>{subtitle}</p>
        {record && <p className={styles.muted}>{t('sampleNotice')}</p>}
      </header>
      {children}
    </div>
  );
}

function Fields({ label, items: fields }: { label: string; items: ReadonlyArray<readonly [string, ReactNode]> }) {
  const { t } = useText();
  return (
    <Card as="section" aria-label={label}>
      <dl className={styles.fields}>
        {fields.map(([key, value]) => (
          <div key={key} className={styles.field}>
            <dt className={styles.muted}>{t(`fields.${key}`)}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}

/** The shared table gives an empty sentence its sides, but no room above and below. */
const Empty = ({ children }: { children: ReactNode }) => <p className={styles.emptyLine}>{children}</p>;

export function WorkOrderList({ allowed, rows }: { allowed: boolean; rows: readonly WorkOrder[] }) {
  const { t, locale, itemName } = useText();
  if (!allowed) return <Blocked title={t('workOrders.title')} message="denied" />;
  const itemOf = (o: WorkOrder) => boms.find((b) => b.id === o.bomId)?.itemId ?? '';
  return (
    <Frame section="workOrders" title={t('workOrders.title')} subtitle={t('sampleNotice')}>
      <Table
        caption={t('workOrders.title')}
        captionHidden
        columns={[
          { key: 'code', header: t('fields.workOrder'), rowHeader: true, render: (o: WorkOrder) => (
            <>
              <Link href={orderHref(o.id)} className={styles.link}><Code>{o.code}</Code></Link>
              <span className={styles.phoneOnly}><Data>{itemName(itemOf(o))}</Data></span>
            </>
          ) },
          { key: 'item', header: t('fields.item'), wrap: true, className: styles.wide, render: (o: WorkOrder) => <Data>{itemName(itemOf(o))}</Data> },
          { key: 'status', header: t('fields.status'), render: (o: WorkOrder) => <Status status={o.status} /> },
          { key: 'quantity', header: t('fields.planned'), numeric: true, render: (o: WorkOrder) => <Quantity value={o.quantity} itemId={itemOf(o)} /> },
          { key: 'produced', header: t('fields.produced'), numeric: true, render: (o: WorkOrder) => <Quantity value={o.produced} itemId={itemOf(o)} /> },
          { key: 'start', header: t('fields.start'), render: (o: WorkOrder) => <time dateTime={o.start}>{dayText(o.start, locale)}</time> },
        ]}
        rows={rows}
        rowKey={(o) => o.id}
        empty={<Empty>{t('workOrders.empty')}</Empty>}
      />
    </Frame>
  );
}

/** `settings` are the module's Blueprint settings; they decide which parts of a record are shown. */
type RecordProps = { allowed: boolean; id: string; settings?: typeof manufacturing };

export function WorkOrderRecord({ allowed, id, settings = manufacturing }: RecordProps) {
  const { t, locale, itemName, label } = useText();
  const opens = useOpens();
  const order = workOrders.find((o) => o.id === id);
  const bom = boms.find((b) => b.id === order?.bomId);
  if (!allowed || !order || !bom) return <Blocked title={t('workOrders.record')} message={allowed ? 'notFound' : 'denied'} />;
  return (
    <Frame section="workOrders" record title={<Code>{order.code}</Code>} status={<Status status={order.status} />}
      subtitle={<>{t('workOrders.record')} · <Data>{itemName(bom.itemId)}</Data></>}>
      <Fields
        label={t('workOrders.record')}
        items={[
          ['planned', <span key="q" className={styles.figure}><Quantity value={order.quantity} itemId={bom.itemId} /></span>],
          ['produced', <span key="p" className={styles.figure}><Quantity value={order.produced} itemId={bom.itemId} /></span>],
          ['start', <time key="d" className={styles.number} dateTime={order.start}>{dayText(order.start, locale)}</time>],
          ['bom', opens(bomHref(bom.id)) ? <Link key="b" href={bomHref(bom.id)} className={styles.link}><Code>{bom.code}</Code></Link> : <Code key="b">{bom.code}</Code>],
        ]}
      />
      <Table
        caption={t('materials.title')}
        columns={[
          { key: 'item', header: t('fields.item'), rowHeader: true, wrap: true, render: (m: Material) => <Data>{itemName(m.itemId)}</Data> },
          { key: 'required', header: t('fields.required'), numeric: true, render: (m: Material) => <Quantity value={m.required} itemId={m.itemId} /> },
          { key: 'transferred', header: t('fields.transferred'), numeric: true, render: (m: Material) => <Quantity value={m.transferred} itemId={m.itemId} /> },
        ]}
        rows={order.materials}
        rowKey={(_, i) => String(i)}
        empty={<Empty>{t('materials.empty')}</Empty>}
      />
      {settings.operations.jobCards && (
        <Table
          caption={t('jobCards.title')}
          columns={[
            { key: 'code', header: t('fields.jobCard'), rowHeader: true, render: (c: JobCard) => <Code>{c.code}</Code> },
            { key: 'status', header: t('fields.status'), render: (c: JobCard) => <Status status={c.status} /> },
            { key: 'operation', header: t('fields.operation'), render: (c: JobCard) => <Data>{label(operations, c.operationId)}</Data> },
            { key: 'workstation', header: t('fields.workstation'), wrap: true, render: (c: JobCard) => <Data>{label(workstations, c.workstationId)}</Data> },
            { key: 'quantity', header: t('fields.planned'), numeric: true, render: (c: JobCard) => <Quantity value={c.quantity} itemId={bom.itemId} /> },
            { key: 'completed', header: t('fields.completed'), numeric: true, render: (c: JobCard) => <Quantity value={c.completed} itemId={bom.itemId} /> },
          ]}
          rows={order.jobCards}
          rowKey={(c) => c.id}
          empty={<Empty>{t('jobCards.empty')}</Empty>}
        />
      )}
    </Frame>
  );
}

export function BomList({ allowed, rows }: { allowed: boolean; rows: readonly Bom[] }) {
  const { t, itemName } = useText();
  if (!allowed) return <Blocked title={t('boms.title')} message="denied" />;
  return (
    <Frame section="boms" title={t('boms.title')} subtitle={t('sampleNotice')}>
      <Table
        caption={t('boms.title')}
        captionHidden
        columns={[
          { key: 'code', header: t('fields.bom'), rowHeader: true, render: (b: Bom) => <Link href={bomHref(b.id)} className={styles.link}><Code>{b.code}</Code></Link> },
          { key: 'item', header: t('fields.item'), wrap: true, render: (b: Bom) => <Data>{itemName(b.itemId)}</Data> },
          { key: 'quantity', header: t('fields.makes'), numeric: true, render: (b: Bom) => <Quantity value={b.quantity} itemId={b.itemId} /> },
        ]}
        rows={rows}
        rowKey={(b) => b.id}
        empty={<Empty>{t('boms.empty')}</Empty>}
      />
    </Frame>
  );
}

export function BomRecord({ allowed, id, settings = manufacturing }: RecordProps) {
  const { t, locale, item, itemName, label } = useText();
  const bom = boms.find((b) => b.id === id);
  if (!allowed || !bom) return <Blocked title={t('boms.record')} message={allowed ? 'notFound' : 'denied'} />;
  const sub = (line: BomLine) => boms.find((b) => b.id === line.bomId);
  return (
    <Frame section="boms" record title={<Code>{bom.code}</Code>} subtitle={<>{t('boms.record')} · <Data>{itemName(bom.itemId)}</Data></>}>
      <Fields
        label={t('boms.record')}
        items={[
          ['makes', <span key="q" className={styles.figure}><Quantity value={bom.quantity} itemId={bom.itemId} /></span>],
          ['itemCode', <Code key="c">{item(bom.itemId)?.code}</Code>],
        ]}
      />
      <Table
        caption={t('components.title')}
        columns={[
          { key: 'item', header: t('fields.item'), rowHeader: true, wrap: true, render: (l: BomLine) => <Data>{itemName(l.itemId)}</Data> },
          { key: 'quantity', header: t('fields.quantity'), numeric: true, render: (l: BomLine) => <Quantity value={l.quantity} itemId={l.itemId} /> },
          ...(settings.bom.multiLevel
            ? [{
                key: 'sub', header: t('fields.subAssembly'),
                render: (l: BomLine) => {
                  const child = sub(l);
                  return child ? <Link href={bomHref(child.id)} className={styles.link}><Code>{child.code}</Code></Link> : <span className={styles.muted}>{t('none')}</span>;
                },
              }]
            : []),
        ]}
        rows={bom.lines}
        rowKey={(_, i) => String(i)}
        empty={<Empty>{t('components.empty')}</Empty>}
      />
      {settings.bom.withOperations && (
        <Table
          caption={t('operations.title')}
          columns={[
            { key: 'operation', header: t('fields.operation'), rowHeader: true, render: (o: BomOperation) => <Data>{label(operations, o.operationId)}</Data> },
            { key: 'workstation', header: t('fields.workstation'), wrap: true, render: (o: BomOperation) => <Data>{label(workstations, o.workstationId)}</Data> },
            { key: 'minutes', header: t('fields.minutes'), numeric: true, render: (o: BomOperation) => <bdi dir="ltr" className={styles.number}>{figureText(o.minutes, locale, 'latn')}</bdi> },
          ]}
          rows={bom.operations}
          rowKey={(_, i) => String(i)}
          empty={<Empty>{t('operations.empty')}</Empty>}
        />
      )}
    </Frame>
  );
}

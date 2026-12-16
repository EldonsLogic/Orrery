'use client';

// WEB-033: BOM and work order screens on fixtures. Read only: nothing is submitted, started or posted from here, and
// stock moves are not shown (Stock Entry is component-only). `allowed` is the host's check, never decided here.
import type { ReactNode } from 'react';
import Link from 'next/link';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Card, Table, type BadgeTone } from '../../ui';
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
      <Alert tone="warning">{t(message)}</Alert>
    </div>
  );
}

function Frame({ section, title, subtitle, record, children }: { section: Section; title: ReactNode; subtitle: string; record?: boolean; children: ReactNode }) {
  const { t } = useText();
  return (
    <div className={styles.page}>
      <nav aria-label={t('nav.label')} className={styles.tabs}>
        {([['workOrders', '/manufacturing/'], ['boms', '/manufacturing/boms/']] as const).map(([id, href]) => (
          <Link key={id} href={href} className={styles.tab} aria-current={id === section ? (record ? 'true' : 'page') : undefined}>
            {t(`nav.${id}`)}
          </Link>
        ))}
      </nav>
      <header className={styles.head}>
        <h1 className={styles.title}>{title}</h1>
        <p className={styles.muted}>{subtitle}</p>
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
          { key: 'code', header: t('fields.workOrder'), rowHeader: true, render: (o: WorkOrder) => <Link href={orderHref(o.id)} className={styles.link}><Code>{o.code}</Code></Link> },
          { key: 'item', header: t('fields.item'), wrap: true, render: (o: WorkOrder) => <Data>{itemName(itemOf(o))}</Data> },
          { key: 'status', header: t('fields.status'), render: (o: WorkOrder) => <Status status={o.status} /> },
          { key: 'quantity', header: t('fields.planned'), numeric: true, render: (o: WorkOrder) => <Quantity value={o.quantity} itemId={itemOf(o)} /> },
          { key: 'produced', header: t('fields.produced'), numeric: true, render: (o: WorkOrder) => <Quantity value={o.produced} itemId={itemOf(o)} /> },
          { key: 'start', header: t('fields.start'), render: (o: WorkOrder) => <time dateTime={o.start}>{dayText(o.start, locale)}</time> },
        ]}
        rows={rows}
        rowKey={(o) => o.id}
        empty={t('workOrders.empty')}
      />
    </Frame>
  );
}

/** `settings` are the module's Blueprint settings; they decide which parts of a record are shown. */
type RecordProps = { allowed: boolean; id: string; settings?: typeof manufacturing };

export function WorkOrderRecord({ allowed, id, settings = manufacturing }: RecordProps) {
  const { t, locale, itemName, label } = useText();
  const order = workOrders.find((o) => o.id === id);
  const bom = boms.find((b) => b.id === order?.bomId);
  if (!allowed || !order || !bom) return <Blocked title={t('workOrders.record')} message={allowed ? 'notFound' : 'denied'} />;
  return (
    <Frame section="workOrders" record title={<Code>{order.code}</Code>} subtitle={t('workOrders.record')}>
      <Fields
        label={t('workOrders.record')}
        items={[
          ['item', <Data key="i">{itemName(bom.itemId)}</Data>],
          ['status', <Status key="s" status={order.status} />],
          ['planned', <Quantity key="q" value={order.quantity} itemId={bom.itemId} />],
          ['produced', <Quantity key="p" value={order.produced} itemId={bom.itemId} />],
          ['start', <time key="d" dateTime={order.start}>{dayText(order.start, locale)}</time>],
          ['bom', <Link key="b" href={bomHref(bom.id)} className={styles.link}><Code>{bom.code}</Code></Link>],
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
        empty={t('materials.empty')}
      />
      {settings.operations.jobCards && (
        <Table
          caption={t('jobCards.title')}
          columns={[
            { key: 'code', header: t('fields.jobCard'), rowHeader: true, render: (c: JobCard) => <Code>{c.code}</Code> },
            { key: 'operation', header: t('fields.operation'), render: (c: JobCard) => <Data>{label(operations, c.operationId)}</Data> },
            { key: 'workstation', header: t('fields.workstation'), wrap: true, render: (c: JobCard) => <Data>{label(workstations, c.workstationId)}</Data> },
            { key: 'status', header: t('fields.status'), render: (c: JobCard) => <Status status={c.status} /> },
            { key: 'quantity', header: t('fields.planned'), numeric: true, render: (c: JobCard) => <Quantity value={c.quantity} itemId={bom.itemId} /> },
            { key: 'completed', header: t('fields.completed'), numeric: true, render: (c: JobCard) => <Quantity value={c.completed} itemId={bom.itemId} /> },
          ]}
          rows={order.jobCards}
          rowKey={(c) => c.id}
          empty={t('jobCards.empty')}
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
        empty={t('boms.empty')}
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
    <Frame section="boms" record title={<Data>{itemName(bom.itemId)}</Data>} subtitle={t('boms.record')}>
      <Fields
        label={t('boms.record')}
        items={[
          ['bom', <Code key="b">{bom.code}</Code>],
          ['itemCode', <Code key="c">{item(bom.itemId)?.code}</Code>],
          ['makes', <Quantity key="q" value={bom.quantity} itemId={bom.itemId} />],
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
        empty={t('components.empty')}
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
          empty={t('operations.empty')}
        />
      )}
    </Frame>
  );
}

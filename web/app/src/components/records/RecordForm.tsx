'use client';

import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Badge, Button, Card, Checkbox, Icon, Select, Table, TextField, type TableColumn } from '../../ui';
import { toolFor, usable } from '../../records/access';
import { executable, summarizeChanges, type ActionModel } from '../../records/actions';
import { buildActivity, buildLines, groupDigits, linkedName, splitTotals, type LinesModel, type TotalLine } from '../../records/detailModel';
import { buildFormModel, type FormField } from '../../records/formModel';
import { demoEntity } from '../../records/demoStore';
import { recordHref } from '../../records/href';
import { pick } from '../../records/labels';
import { submitAction, type Save, type SubmitResult } from '../../records/submitAction';
import type { Caller, RecordsData } from '../../records/types';
import { CellView, DayText, MoneyText } from './Cells';
import { LangText } from '../../ui/LangText';
import { ConfirmWrite } from './ConfirmWrite';
import { StatusBadge } from './StatusBadge';
import styles from './Records.module.css';

export type RecordFormProps = {
  data: RecordsData; entityId: string; caller: Caller; recordId?: string; /** Workspace for the demo store (WEB-062). */ scope?: string;
  save?: Save;
  /** Said under the title, in place of the read-only line. */
  note?: ReactNode;
  /** Said after the note or the read-only line. */
  also?: ReactNode;
  /** A new record takes one line: an item and a quantity, under the name this record's lines have for it. */
  line?: { quantity?: string };
};

function Control({ f, value, onChange, t }: { f: FormField; value: string; onChange: (v: string) => void; t: (k: string) => string }) {
  const common = { label: f.label, required: f.required, disabled: f.readOnly, requiredMark: f.required ? t('required') : undefined };
  if (f.control === 'boolean') return <Checkbox label={f.label} checked={value === 'true'} disabled={f.readOnly} onChange={(e) => onChange(String(e.target.checked))} />;
  if (f.control === 'select' || f.control === 'link') {
    return (
      <Select {...common} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{t('choose')}</option>
        {f.options?.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </Select>
    );
  }
  // Numbers, amounts, phones and dates stay left-to-right inside a right-to-left page.
  const ltr = f.control === 'numeric' || f.control === 'date';
  const phone = f.inputType === 'tel'; // no amount: it stands where the other numbers of the company stand
  return (
    <TextField {...common} name={f.id} type={f.inputType} numeric={ltr && !phone} dir={phone ? 'ltr' : undefined} maxLength={f.maxLength} value={value}
      hint={f.suffix} onChange={(e) => onChange(e.target.value)} />
  );
}

function Lines({ lines, totals, emptyText, totalsLabel }: { lines: LinesModel; totals: ReadonlyArray<TotalLine>; emptyText: string; totalsLabel: string }) {
  type Row = { key: string; cells: LinesModel['rows'][number]['cells'] };
  const told = lines.columns.filter((c, i) => i === 0 || !lines.rows.length || lines.rows.some((r) => r.cells.some((x) => x.columnId === c.id && (x.text || x.money)))); // a column that is empty in every line is left out
  const columns: TableColumn<Row>[] = told.map((c, i) => ({
    key: c.id, header: c.label, numeric: c.numeric, rowHeader: i === 0,
    render: (r) => <CellView cell={r.cells.find((x) => x.columnId === c.id)} />,
  }));
  return (
    <Card as="section" aria-labelledby={`lines-${lines.id}`} className={styles.section}>
      <h2 id={`lines-${lines.id}`} className={styles.sectionTitle}>{lines.title}</h2>
      <Table className={styles.linesTable} caption={lines.title} captionHidden columns={columns} rows={lines.rows as Row[]} rowKey={(r) => r.key}
        empty={<p className={styles.emptyLine}>{emptyText}</p>} />
      {lines.rows.length ? <LineCards lines={{ ...lines, columns: told }} /> : null}
      {totals.length ? <Totals totals={totals} label={totalsLabel} /> : null}
    </Card>
  );
}

/** Phones: each line as a row with its first column as the title, the middle columns as a caption and the last amount at the end. */
function LineCards({ lines }: { lines: LinesModel }) {
  const [head, ...rest] = lines.columns;
  const amount = [...rest].reverse().find((c) => c.kind === 'money');
  const middle = rest.filter((c) => c !== amount);
  return (
    <ul className={styles.lineCards} data-layout="cards">
      {lines.rows.map((r) => {
        const cell = (id?: string) => r.cells.find((x) => x.columnId === id);
        return (
          <li key={r.key} className={styles.lineCard}>
            <span className={styles.cardMeta}>
              <span className={styles.cardId}><CellView cell={cell(head?.id)} /></span>
              <span className={styles.lineCaption}>
                {middle.map((c) => (
                  <span key={c.id}>{c.label} <CellView cell={cell(c.id)} /></span>
                ))}
              </span>
            </span>
            {amount ? <span className={styles.cardAmount}><CellView cell={cell(amount.id)} /></span> : null}
          </li>
        );
      })}
    </ul>
  );
}

function Totals({ totals, label }: { totals: ReadonlyArray<TotalLine>; label: string }) {
  return (
    <dl className={styles.totals} aria-label={label}>
      {totals.map((x) => (
        <div key={x.id} className={styles.totalRow} data-grand={x.grand ? 'true' : undefined}>
          <dt>{x.label}</dt>
          <dd>{x.value ? <MoneyText money={{ value: x.value, currency: x.currency }} /> : '—'}</dd>
        </div>
      ))}
    </dl>
  );
}

export function RecordForm({ data, entityId, caller, recordId, scope, save = submitAction, note, also, line }: RecordFormProps) {
  const td = useTranslations('records.demo');
  const t = useTranslations('records.form');
  const ta = useTranslations('records.actions');
  const te = useTranslations('records.import.errors');
  const locale = useLocale();
  const model = buildFormModel(data, entityId, caller, locale, recordId);
  const initial = Object.fromEntries((model?.fields ?? []).map((f) => [f.id, f.value]));
  const [values, setValues] = useState<Record<string, string>>(initial);
  const [pending, setPending] = useState<ActionModel | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<SubmitResult | null>(null);
  const answer = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (result) answer.current?.focus();
  }, [result]);
  if (!model) return <p role="alert"><span hidden data-page-state="error" />{t('noAccess')}</p>; // deny by default

  const entity = data.entities.find((e) => e.id === entityId)!;
  const plural = pick(entity.pluralLabels, locale, entityId);
  const { fields, totals } = splitTotals(data, model);
  const lines = buildLines(data, entityId, caller, locale, recordId);
  const activity = recordId ? buildActivity(data, entityId, caller, locale, recordId) : [];
  const when = new Intl.DateTimeFormat(locale, { dateStyle: 'medium', timeStyle: 'short', numberingSystem: 'latn', calendar: 'gregory', timeZone: 'UTC' } as Intl.DateTimeFormatOptions);
  const day = new Intl.DateTimeFormat(locale, { dateStyle: 'medium', numberingSystem: 'latn', calendar: 'gregory', timeZone: 'UTC' } as Intl.DateTimeFormatOptions); // an event with a date and no time

  const label = (a: ActionModel) => pick(a.labels, locale, ta(a.kind));
  const writable = model.fields.filter((f) => !f.readOnly).map((f) => f.id);
  // A record the plan names is headed by that name, with its code beside it; `initial` holds only fields the caller may see.
  const name = model.recordId ? initial[`${entityId}_name`] : undefined;
  const code = model.recordId ? <bdi dir="ltr" className={styles.recordNumber}>{model.recordId}</bdi> : null;

  async function send(a: ActionModel) {
    setBusy(true);
    try {
      setResult(await save({ entityId, recordId, action: a, values, scope }));
    } catch {
      setResult({ status: 'refused' });
    } finally {
      setBusy(false);
      setPending(null);
    }
  }
  // A demo order takes one item and a quantity; its amounts are computed from the item's price.
  const demoLine = !!line || (!recordId && entityId === 'sales_order' && demoEntity(entityId));
  const set = (id: string, v: string) => setValues({ ...values, [id]: v });
  const created = !recordId && result?.status === 'saved_demo';
  const run = (a: ActionModel) => {
    if (!executable(a)) return; // needs approval: never executed here
    if (a.mode === 'confirm') setPending(a);
    else void send(a);
  };
  const button = (a: ActionModel) =>
    executable(a) ? (
      <Button key={a.id} variant={a.kind === 'cancel' ? 'danger' : 'secondary'} onClick={() => run(a)} loading={busy}>{label(a)}</Button>
    ) : (
      <span key={a.id} className={styles.gated}>
        <Button variant="secondary" disabled>{label(a)}</Button> <Badge tone="warning">{ta('needsApproval')}</Badge>
      </span>
    );
  const onSubmit = (e: FormEvent) => { e.preventDefault(); if (model.saveAction) run(model.saveAction); };
  const saveLabel = model.saveAction ? label(model.saveAction) : '';
  const pendingChanges = pending
    ? summarizeChanges(writable, initial, values).map((c) => ({ ...c, label: model.fields.find((f) => f.id === c.fieldId)?.label ?? c.fieldId }))
    : [];
  // Cancel first (start side), then the other actions, the save last (end side) as the one primary button.
  const ordered = [...model.actions.filter((a) => a.kind === 'cancel'), ...model.actions.filter((a) => a.kind !== 'cancel')];

  /** A read-only value as text: option labels, linked names (a link only if the caller may open it), amounts and dates left-to-right. */
  const readValue = (f: FormField): ReactNode => {
    const v = values[f.id] ?? '';
    if (!v) return <span className={styles.none}>—</span>;
    const def = entity.fields.find((x) => x.id === f.id);
    if (def?.type === 'link' && def.target) {
      const may = usable(toolFor(data.tools, def.target, 'get'), caller);
      const text = <LangText text={linkedName(data, def.target, v, caller) ?? v} />;
      return may ? <a className={styles.cellLink} href={recordHref(def.target, v)}>{text}</a> : text;
    }
    if (f.control === 'select') return f.options?.find((o) => o.value === v)?.label ?? v;
    if (f.control === 'boolean') return v === 'true' ? t('yes') : t('no');
    if (f.suffix) return <MoneyText money={{ value: v, currency: f.suffix }} />;
    if (f.control === 'numeric') return <bdi dir="ltr" className={styles.num}>{def?.type === 'phone' ? v : groupDigits(v)}</bdi>;
    if (f.control === 'date') return <span className={styles.num}><DayText value={v} /></span>;
    return <bdi>{v}</bdi>;
  };

  return (
    <div className={styles.screen}>
      <a className={styles.back} href={recordHref(entityId)}><Icon name="back" />{plural}</a>
      <header className={styles.recordHead}>
        <div className={styles.headText}>
          {model.recordId ? <p className={styles.eyebrow}>{model.title}</p> : null}
          <div className={styles.titleRow}>
            <h1 className={styles.title}>{name ? <LangText text={name} /> : (code ?? t('titleNew', { entity: model.title }))}</h1>
            {name ? <span className={styles.caption}>{code}</span> : null}
            {model.stateLabel ? <StatusBadge label={model.stateLabel} tone={model.stateTone} /> : null}
          </div>
        </div>
        <div className={styles.headActions} role="group" aria-label={t('actionsLabel')}>
          {ordered.map(button)}
          {model.saveAction ? (
            executable(model.saveAction) ? <Button type="submit" form="record-form" loading={busy} disabled={created}>{saveLabel}</Button> : button(model.saveAction)
          ) : null}
        </div>
      </header>

      {note ?? null}
      {!note && model.mode === 'view' ? <p className={styles.note}><Icon name="lock" />{t('readOnly')}</p> : null}
      {also}
      {result ? (
        <Alert ref={answer} tabIndex={-1} tone={['refused', 'invalid', 'not_kept'].includes(result.status) ? 'warning' : result.status === 'saved_demo' ? 'success' : 'info'}>
          {result.status === 'invalid' ? result.errors.map((e) => <p key={e.fieldId}>{`${model.fields.find((f) => f.id === e.fieldId)?.label ?? (e.fieldId === 'demo_item' ? td('item') : e.fieldId)}: ${te(e.code)}`}</p>) : t(`result.${result.status}`)}
          {created && result.status === 'saved_demo' ? (
            <> <a className={styles.cellLink} href={recordHref(entityId, result.recordId)}>{td('open', { id: result.recordId })}</a></>
          ) : null}
        </Alert>
      ) : null}

      <div className={styles.detailGrid}>
        <div className={styles.detailMain}>
          <Card as="section" aria-labelledby="record-details" className={styles.section}>
            <h2 id="record-details" className={styles.sectionTitle}>{t('details')}</h2>
            <form id="record-form" onSubmit={onSubmit} className={styles.fieldGrid}>
              {fields.map((f) =>
                f.readOnly ? (
                  <div key={f.id} className={styles.readField}>
                    <span className={styles.readLabel}>{f.label}</span>
                    <span className={styles.readValue}>{readValue(f)}</span>
                  </div>
                ) : (
                  <Control key={f.id} f={f} value={values[f.id] ?? ''} onChange={(v) => set(f.id, v)} t={t} />
                ),
              )}
              {demoLine ? (
                <>
                  <Select label={td('item')} required requiredMark={t('required')} value={values.demo_item ?? ''} onChange={(e) => set('demo_item', e.target.value)}>
                    <option value="">{t('choose')}</option>
                    {(data.rows.item ?? []).map((r) => <option key={r.id} value={r.id}>{`${r.id} - ${String(r.item_name)}`}</option>)}
                  </Select>
                  <TextField label={line?.quantity ?? td('quantity')} name="demo_qty" type="number" numeric required requiredMark={t('required')} min={1} max={9999} step={1}
                    value={values.demo_qty ?? ''} onChange={(e) => set('demo_qty', e.target.value)} />
                </>
              ) : null}
            </form>
          </Card>
          {lines.map((l, i) => (
            <Lines key={l.id} lines={l} totals={i === lines.length - 1 ? totals : []} emptyText={t('linesEmpty')} totalsLabel={t('totals')} />
          ))}
          {lines.length === 0 && totals.length ? (
            <Card as="section" aria-label={t('totals')} className={styles.section}><Totals totals={totals} label={t('totals')} /></Card>
          ) : null}
        </div>
        {activity.length ? (
          <aside className={styles.detailSide} aria-labelledby="record-activity">
            <Card className={styles.section}>
              <h2 id="record-activity" className={styles.sectionTitle}><Icon name="history" />{t('activity')}</h2>
              <ol className={styles.timeline}>
                {activity.map((a) => (
                  <li key={a.key} className={styles.event}>
                    <span className={styles.eventText}>
                      {t(`event.${a.event}`, { name: a.by })}
                      {a.stateLabel ? <> <StatusBadge label={a.stateLabel} tone={a.tone} /></> : null}
                    </span>
                    <time dateTime={a.at} className={styles.eventTime}>{(a.at.length === 10 ? day : when).format(new Date(a.at))}</time>
                  </li>
                ))}
              </ol>
            </Card>
          </aside>
        ) : null}
      </div>

      {pending ? (
        <ConfirmWrite actionLabel={label(pending)} entityLabel={model.title} recordId={model.recordId} risk={pending.risk}
          changes={pendingChanges} sensitive={pending.effects.ledger || pending.effects.tax || pending.effects.externalSend}
          busy={busy} onConfirm={() => void send(pending)} onCancel={() => setPending(null)} />
      ) : null}
    </div>
  );
}

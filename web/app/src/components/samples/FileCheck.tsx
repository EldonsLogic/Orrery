'use client';

import Link from 'next/link';
import { useState } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { recordHref } from '../../records/href';
import { files, type FileRow, type Files, type Finding, type Status } from '../../samples/samples';
import { Alert, Badge, Button, Icon, Select, Table, type TableColumn } from '../../ui';
import practice from '../practice/Practice.module.css';
import styles from './Samples.module.css';

const STATUSES = ['ready', 'ask', 'stopped'] as const;
const TONE = { ready: 'success', ask: 'warning', stopped: 'danger' } as const;
const REASONS: Record<string, string> = {
  'PRE-204': 'hijri',
  'PRE-301': 'wrongTotal',
  'PRE-401': 'duplicate',
  'PRE-601': 'quantity',
  'PRE-702': 'currency',
  'PRE-801': 'names',
};

type Row = FileRow & Record<string, unknown>;

/** A small made-up file and what the product's check found in it (WEB-062). It takes no file. */
export function FileCheck({ data = files }: { data?: Files | null }) {
  const t = useTranslations('demoFiles');
  const locale = useLocale();
  const [show, setShow] = useState<Status | 'all'>('all');
  const [open, setOpen] = useState(() => data?.rows.find((r) => r.status === 'stopped')?.row);
  // The import takes an answer only for one name written two ways (importer/upstream.py); a row held for anything else
  // has to be corrected in the file, so it counts as stopped.
  const rows = (data?.rows ?? []).map((r) =>
    r.status === 'ask' && !r.findings.every((f) => f.code === 'PRE-801' || f.code === 'PRE-802') ? { ...r, status: 'stopped' as const } : r,
  ) as Row[];
  const count = (s: Status) => rows.filter((r) => r.status === s).length;
  const chosen = rows.find((r) => r.row === open && (show === 'all' || r.status === show)) ?? rows.find((r) => r.status === show && r.findings.length > 0);
  const reason = ({ code, params }: Finding) =>
    t(REASONS[code] ?? 'other', {
      stated: params.stated ?? '',
      expected: params.expected ?? '',
      qty: params.qty ?? '',
      currency: params.currency ?? '',
      base: params.base ?? '',
      variants: new Intl.ListFormat(locale, { type: 'conjunction' }).format(params.variants ?? []),
    });

  const columns: TableColumn<Row>[] = [
    { key: 'row', header: t('row'), rowHeader: true },
    {
      key: 'status',
      header: t('status'),
      render: (r) =>
        r.findings.length === 0 ? (
          <Badge tone={TONE[r.status]}>{t(r.status)}</Badge>
        ) : (
          <Button variant="secondary" className={styles[r.status]} aria-pressed={chosen?.row === r.row} aria-label={t('open', { status: t(r.status), row: r.row })} onClick={() => setOpen(r.row)}>
            <Icon name={r.status === 'stopped' ? 'statusStopped' : 'statusWaiting'} />
            {t(r.status)}
          </Button>
        ),
    },
    { key: 'number', header: t('number'), render: (r) => <bdi dir="ltr">{r.number}</bdi> },
    { key: 'date', header: t('date'), render: (r) => <bdi dir="ltr">{r.date}</bdi> },
    { key: 'party', header: t('party'), render: (r) => <bdi>{r.party}</bdi> },
    { key: 'qty', header: t('amount'), numeric: true, render: (r) => <bdi dir="ltr">{`${r.qty} × ${r.unit_price}`}</bdi> },
    { key: 'total', header: t('total'), numeric: true, render: (r) => <bdi dir="ltr">{`${r.total} ${r.currency}`}</bdi> },
  ];

  return (
    <div className={practice.page}>
      <header className={practice.head}>
        <h1 className={practice.title}>{t('title')}</h1>
        <p className={practice.intro}>{t('intro')}</p>
      </header>
      {data ? (
        <>
          <p className={practice.result}>{t('summary', { ready: count('ready'), ask: count('ask'), stopped: count('stopped') })}</p>
          <Select label={t('filter')} className={styles.choose} value={show} onChange={(e) => setShow(e.target.value as Status | 'all')}>
            <option value="all">{t('all')}</option>
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {t(s)}
              </option>
            ))}
          </Select>
          <Table caption={t('caption')} captionHidden columns={columns} rows={rows.filter((r) => show === 'all' || r.status === show)} rowKey={(r) => r.row} />
          <div role="status" className={styles.why}>
            {chosen ? (
              <Alert role="presentation" tone={chosen.status === 'stopped' ? 'danger' : 'warning'} title={t('rowTitle', { row: chosen.row, number: chosen.number, status: t(chosen.status) })}>
                {chosen.findings.map((f) => (
                  <p key={f.code}>{reason(f)}</p>
                ))}
                <p>{t(chosen.status === 'ask' ? 'askThen' : 'stoppedThen')}</p>
              </Alert>
            ) : null}
          </div>
          <p className={practice.note}>
            {t.rich('note', {
              link: (words) => (
                <Link href={recordHref('customer')} className={practice.inlineLink}>
                  {words}
                </Link>
              ),
            })}
          </p>
        </>
      ) : (
        <Alert tone="warning" title={t('unreadable')}><span hidden data-page-state="error" /></Alert>
      )}
    </div>
  );
}

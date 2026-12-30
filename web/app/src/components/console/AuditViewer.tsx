'use client';

import { useState, type ReactNode } from 'react';
import { useTranslations } from 'next-intl';
import { Badge, Select, Table } from '../../ui';
import { actorOf, buildAuditView, distinct } from '../../console/audit';
import { formatUtc } from '../../console/grants';
import type { AuditEntry } from '../../console/types';
import { useConsole } from './ConsoleProvider';
import { usePersonName } from '../../console/names';
import { AuditGate } from './AuditGate';
import { useViewAudit } from './useViewAudit';
import { LangText } from '../../ui/LangText';
import styles from './Console.module.css';

// Recorded action codes with a label. Message keys use `_`: next-intl reads a dot as nesting.
const LABELLED = new Set(['support.request', 'support.approve', 'support.granted', 'support.revoke', 'support.access']);

/** Grant and access events, read only. Support sees its own entries; wider roles see all. */
export function AuditViewer() {
  const t = useTranslations('console.audit');
  const who = usePersonName();
  const { data, session } = useConsole();
  const [tenant, setTenant] = useState('');
  const [actor, setActor] = useState('');
  const [action, setAction] = useState('');
  const gate = useViewAudit('audit');
  if (session.status !== 'ready') return null;
  // The title stays while the view is not recorded, so the page always says where the person is.
  const page = (content: ReactNode) => (
    <section className={styles.page} aria-labelledby="audit-h">
      <header className={styles.head}>
        <h1 id="audit-h">{t('title')}</h1>
        <p className={styles.intro}>{t('intro')}</p>
      </header>
      {content}
    </section>
  );
  if (gate !== 'ok') return page(<AuditGate state={gate} />);

  const visible = buildAuditView(data.audit, session.roles, session.staffId);
  const rows = buildAuditView(data.audit, session.roles, session.staffId, { tenant, actor, action }, data.grants);
  const opts = (vals: string[], label: (v: string) => string) =>
    vals.map((v) => (
      <option key={v} value={v}>
        {label(v)}
      </option>
    ));
  const actionLabel = (code: string) =>
    LABELLED.has(code) ? t(`actions.${code.replace('.', '_')}`) : t('actions.unknown', { code });
  const tenantName = (id: string) => data.tenants.find((x) => x.tenantId === id)?.name ?? id;
  return page(
    <>
      <div className={styles.filters}>
        <Select label={t('tenant')} value={tenant} onChange={(e) => setTenant(e.target.value)}>
          <option value="">{t('any')}</option>
          {opts(distinct(visible.map((e) => e.tenant)), tenantName)}
        </Select>
        <Select label={t('actor')} value={actor} onChange={(e) => setActor(e.target.value)}>
          <option value="">{t('any')}</option>
          {opts(distinct(visible.map((e) => actorOf(e, data.grants))), who)}
        </Select>
        <Select label={t('action')} value={action} onChange={(e) => setAction(e.target.value)}>
          <option value="">{t('any')}</option>
          {opts(distinct(visible.map((e) => e.action)), actionLabel)}
        </Select>
      </div>
      <div className={styles.tableWrap}>
        <Table<AuditEntry & Record<string, unknown>>
          caption={t('caption')}
          captionHidden
          rows={rows}
          rowKey={(e) => e.seq}
          empty={t('empty')}
          columns={[
            { key: 'at', header: t('col.at'), rowHeader: true, render: (e) => <bdi dir="ltr" className={styles.countdown}>{formatUtc(e.at)}</bdi> },
            { key: 'action', header: t('col.action'), render: (e) => (e.action === 'support.granted' && e.subject ? t('actions.granted_to', { name: who(e.subject) }) : actionLabel(e.action)) },
            { key: 'decision', header: t('col.decision'), render: (e) => <Badge tone={e.decision === 'allow' ? 'success' : 'danger'}>{t(`decision.${e.decision}`)}</Badge> },
            { key: 'actor', header: t('col.actor'), render: (e) => <bdi>{who(actorOf(e, data.grants) ?? '-')}</bdi> },
            { key: 'tenant', header: t('col.tenant'), render: (e) => (e.tenant ? <LangText text={tenantName(e.tenant)} /> : '-') },
            { key: 'code', header: t('col.code'), render: (e) => (e.code === 'OK' || e.code === 'IDN-044' ? t(`codes.${e.code}`) : <bdi dir="ltr" className={styles.mono}>{e.code}</bdi>) },
          ]}
        />
      </div>
    </>,
  );
}

'use client';

import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Badge, Button, Select } from '../../ui';
import { useConsole } from '../console/ConsoleProvider';
import { AuditGate } from '../console/AuditGate';
import { useViewAudit } from '../console/useViewAudit';
import { onlineDemo } from '../../lib/live';
import { can } from '../../console/access';
import { inLanguage } from '../../factory/fixture';
import { countByStatus, filterByStatus, statusTone } from '../../factory/model';
import { fixturePort, type FactoryReviewPort, type ListResult } from '../../factory/port';
import { plainText } from '../../factory/text';
import { REQUEST_STATUSES, type RequestStatus } from '../../factory/types';
import { RequestDetail } from './RequestDetail';
import { useRequestName } from './requestName';
import { LoadingMark } from '../marks/LoadingMark';
import styles from './Factory.module.css';

/**
 * Component requests for staff to review (PLT-014). Read-only apart from the decisions that go to the injected port.
 * Shows no data until the view audit resolved (like every console screen) and none to a session without the
 * factory view permission. The default port is the fixture port (no backend).
 */
export function FactoryScreen({ port = fixturePort }: { port?: FactoryReviewPort }) {
  const t = useTranslations('console.factory');
  const te = useTranslations('console.factory.errors');
  const nameOf = useRequestName(port);
  const locale = useLocale() === 'ar' ? 'ar' : 'en';
  const { session } = useConsole();
  const gate = useViewAudit('component_requests');
  const allowed = session.status === 'ready' && can(session.roles, 'factory.view');
  const [load, setLoad] = useState<'loading' | ListResult>('loading');
  const [status, setStatus] = useState<RequestStatus | ''>('');
  const [selected, setSelected] = useState<string | null>(null);
  // On a phone the open item replaces the list, so "Back" puts focus on the row it was opened from, or on the title if the row is gone.
  const opened = useRef<HTMLButtonElement | null>(null);
  const title = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    const row = opened.current;
    if (selected !== null || !row) return;
    opened.current = null;
    (row.isConnected ? row : title.current)?.focus();
  }, [selected]);
  // A reload that fails, or no longer lists the open item, removes the detail that held focus.
  useEffect(() => {
    if (selected === null || load === 'loading' || (load.ok && load.requests.some((x) => x.id === selected))) return;
    if (document.activeElement === document.body) title.current?.focus();
  }, [load, selected]);

  const reload = useCallback(() => {
    let live = true;
    port
      .list()
      .then((r) => live && setLoad(r))
      .catch(() => live && setLoad({ ok: false, code: 'unavailable' }));
    return () => {
      live = false;
    };
  }, [port]);
  useEffect(() => {
    if (!allowed || gate !== 'ok') return;
    return reload();
  }, [allowed, gate, reload]);

  if (session.status !== 'ready') return null;
  // The title stays in every state, so the page always says where the person is.
  const page = (content: ReactNode) => (
    <section className={styles.screen} aria-labelledby="factory-h">
      <h1 id="factory-h" ref={title} tabIndex={-1}>{t('title')}</h1>
      {content}
    </section>
  );
  if (!allowed) {
    return page(
      <Alert tone="danger" title={t('noAccess.title')}>
        <span hidden data-page-state="error" />
        {t('noAccess.body')}
      </Alert>,
    );
  }
  if (gate !== 'ok') return page(<AuditGate state={gate} />);

  const body = () => {
    if (load === 'loading') return <><span hidden data-page-state="loading" /><LoadingMark label={t('loading')} /></>;
    if (!load.ok)
      return (
        <Alert tone="danger" title={t('error.title')}>
          <span hidden data-page-state="error" />
          <p>{te.has(load.code) ? te(load.code) : te('other')}</p>
          <Button variant="secondary" className={styles.retry} onClick={() => { title.current?.focus(); setLoad('loading'); reload(); }}>
            {t('error.retry')}
          </Button>
        </Alert>
      );
    if (load.requests.length === 0) return <p role="status">{t('list.none')}</p>;
    const requests = port.sample ? inLanguage(load.requests, locale) : load.requests;
    const counts = countByStatus(requests);
    const rows = filterByStatus(requests, status);
    const open = requests.find((r) => r.id === selected) ?? null;
    return (
      <div className={styles.layout} data-selected={open ? 'true' : 'false'}>
        <div className={styles.listPane}>
          <Select label={t('filter.status')} value={status} onChange={(e) => setStatus(e.target.value as RequestStatus | '')}>
            <option value="">{t('filter.all', { n: requests.length })}</option>
            {REQUEST_STATUSES.map((s) => (
              <option key={s} value={s}>
                {t(`status.${s}`)} ({counts[s]})
              </option>
            ))}
          </Select>
          {rows.length === 0 ? (
            <p role="status">{t('list.empty')}</p>
          ) : (
            <ul role="list" className={styles.list} aria-label={t('list.caption')}>
              {rows.map((r) => (
                <li key={r.id}>
                  <button type="button" className={styles.item} aria-current={r.id === selected ? 'true' : undefined} ref={(el) => { if (el && r.id === selected) opened.current = el; }} onClick={() => setSelected(r.id)}>
                    <span className={styles.itemTop}>
                      <bdi dir="auto" className={styles.plain}>{nameOf(r)}</bdi>
                      <Badge tone={statusTone(r.status)}>{t.has(`status.${r.status}`) ? t(`status.${r.status}`) : plainText(r.status, 40)}</Badge>
                    </span>
                    <bdi dir="ltr" data-code className={styles.id}>{plainText(r.id, 40)}</bdi>
                    <span className={styles.note}>{t('list.tenants', { n: Object.values(r.tenants ?? {}).filter((e) => Array.isArray(e) && e.length > 0).length })}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className={styles.detailPane}>
          {open ? (
            <>
              <Button autoFocus variant="ghost" className={styles.back} onClick={() => setSelected(null)}>
                {t('detail.back')}
              </Button>
              <RequestDetail record={open} reviewer={{ staffId: session.staffId, roles: session.roles }} minTenants={load.minTenants} port={port} locale={locale} onDone={() => reload()} />
            </>
          ) : rows.length > 0 ? (
            <p className={styles.note}>{t('detail.pick')}</p>
          ) : null}
        </div>
      </div>
    );
  };

  // The notes speak of the requests and their buttons: they go when there are none to show.
  const none = load !== 'loading' && !(load.ok && load.requests.length > 0);
  return page(
    <>
      <p>{t('intro')}</p>
      {port.sample && !none ? <Alert tone="info">{t('sampleNote')}</Alert> : null}
      {none ? null : <Alert tone="info">{t(onlineDemo() ? 'demoNote' : 'serverNote')}</Alert>}
      {body()}
    </>,
  );
}

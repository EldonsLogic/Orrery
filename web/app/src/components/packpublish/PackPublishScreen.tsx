'use client';

import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Badge, Button } from '../../ui';
import { useConsole } from '../console/ConsoleProvider';
import { AuditGate } from '../console/AuditGate';
import { useViewAudit } from '../console/useViewAudit';
import { LoadingMark } from '../marks/LoadingMark';
import { can } from '../../console/access';
import { createReloader, stageIcon, stageOf, stageTone } from '../../packpublish/model';
import { createHttpPort, packsLive } from '../../packpublish/httpPort';
import { fixturePort, type ListResult, type PackPublishPort } from '../../packpublish/port';
import { plainText } from '../../factory/text';
import { PackDetail } from './PackDetail';
import styles from './PackPublish.module.css';

// The in-memory port unless the build switches the staff routes on.
const defaultPort = packsLive() ? createHttpPort() : fixturePort;

/**
 * Staff screen for publishing country pack versions (WEB-050, ADR-0150). Shows nothing until the view audit resolved and
 * nothing for a session without `packs.view`; with the real port the server decides again who may read a pack.
 */
export function PackPublishScreen({ port = defaultPort }: { port?: PackPublishPort }) {
  const t = useTranslations('console.packs');
  const te = useTranslations('console.packs.errors');
  const locale = useLocale() === 'ar' ? 'ar' : 'en';
  const { session } = useConsole();
  const gate = useViewAudit('pack_publishing');
  const allowed = session.status === 'ready' && can(session.roles, 'packs.view');
  const [load, setLoad] = useState<'loading' | ListResult>('loading');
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
    if (selected === null || load === 'loading' || (load.ok && load.drafts.some((x) => x.id === selected))) return;
    if (document.activeElement === document.body) title.current?.focus();
  }, [load, selected]);

  // Only the newest list call may set state, and none starts or lands after cleanup (also for reloads from a button or onDone).
  const loader = useMemo(() => createReloader(() => port.list(), setLoad), [port]);
  const reload = loader.reload;
  useEffect(() => {
    if (!allowed || gate !== 'ok') return;
    loader.start();
    return () => loader.stop();
  }, [allowed, gate, loader]);

  if (session.status !== 'ready') return null;
  // The title stays in every state, so the page always says where the person is.
  const page = (content: ReactNode) => (
    <section className={styles.screen} aria-labelledby="packs-h">
      <h1 id="packs-h" ref={title} tabIndex={-1}>{t('title')}</h1>
      {content}
    </section>
  );
  if (!allowed) return page(<Alert tone="danger" title={t('noAccess.title')}><span hidden data-page-state="error" />{t('noAccess.body')}</Alert>);
  if (gate !== 'ok') return page(<AuditGate state={gate} />);

  const body = () => {
    if (load === 'loading') return <><span hidden data-page-state="loading" /><LoadingMark label={t('loading')} /></>;
    if (!load.ok)
      return (
        <Alert tone="danger" title={t('error.title')}>
          <span hidden data-page-state="error" />
          <p>{te.has(load.code) ? te(load.code) : te('other')}</p>
          <Button variant="secondary" onClick={() => { title.current?.focus(); setLoad('loading'); reload(); }}>{t('error.retry')}</Button>
        </Alert>
      );
    const open = load.drafts.find((d) => d.id === selected) ?? null;
    return (
      <div className={styles.layout} data-selected={open ? 'true' : 'false'}>
        <div className={styles.listPane}>
          {load.drafts.length === 0 ? (
            <p role="status">{t('list.empty')}</p>
          ) : (
            <ul className={styles.list} aria-label={t('list.caption')}>
              {load.drafts.map((d) => {
                const stage = stageOf(d);
                return (
                  <li key={d.id}>
                    <button type="button" className={styles.item} aria-current={d.id === selected ? 'true' : undefined} ref={(el) => { if (el && d.id === selected) opened.current = el; }} onClick={() => setSelected(d.id)}>
                      <span className={styles.itemTop}>
                        <span className={styles.itemTitle}>{t(`countries.${d.country}`)}</span>
                        <bdi dir="ltr" className={styles.code}>{plainText(d.version, 40)}</bdi>
                        {d.changeKind === 'urgent' ? <Badge tone="danger" icon="!">{t('kind.urgent')}</Badge> : null}
                      </span>
                      <Badge tone={stageTone(stage)} icon={stageIcon(stage)}>{t(`stage.${stage}`)}</Badge>
                      <span className={styles.note}>{t('list.changes', { n: d.changes.length })}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
        <div className={styles.detailPane}>
          {open ? (
            <>
              <Button autoFocus variant="ghost" className={styles.back} onClick={() => setSelected(null)}>{t('detail.back')}</Button>
              <PackDetail key={open.id} draft={open} me={load.me} port={port} locale={locale} onDone={() => reload()} />
            </>
          ) : (
            <p className={styles.note}>{t('detail.pick')}</p>
          )}
        </div>
      </div>
    );
  };

  return page(
    <>
      <p>{t('intro')}</p>
      {port.live ? null : <Alert tone="info">{t('sampleNote')}</Alert>}
      {body()}
    </>,
  );
}

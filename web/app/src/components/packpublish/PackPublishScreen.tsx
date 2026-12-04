'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Badge, Button } from '../../ui';
import { useConsole } from '../console/ConsoleProvider';
import { AuditGate } from '../console/AuditGate';
import { useViewAudit } from '../console/useViewAudit';
import { LoadingMark } from '../marks/LoadingMark';
import { can } from '../../console/access';
import { stageIcon, stageOf, stageTone } from '../../packpublish/model';
import { fixturePort, type ListResult, type PackPublishPort } from '../../packpublish/port';
import { plainText } from '../../factory/text';
import { PackDetail } from './PackDetail';
import styles from './PackPublish.module.css';

/**
 * Staff screen for publishing country pack versions (WEB-050). Shows nothing until the view audit resolved and nothing for
 * a session without the staff view permission (it reuses the factory view permission until a pack-specific one is
 * decided, Q-470). The default port is the in-memory fake: no backend.
 */
export function PackPublishScreen({ port = fixturePort }: { port?: PackPublishPort }) {
  const t = useTranslations('console.packs');
  const te = useTranslations('console.packs.errors');
  const locale = useLocale() === 'ar' ? 'ar' : 'en';
  const { session } = useConsole();
  const gate = useViewAudit('pack_publishing');
  const allowed = session.status === 'ready' && can(session.roles, 'factory.view');
  const [load, setLoad] = useState<'loading' | ListResult>('loading');
  const [selected, setSelected] = useState<string | null>(null);

  // Only the newest list call may set state, and none after unmount (also for reloads started from a button or onDone).
  const latest = useRef(0);
  const reload = useCallback(() => {
    const mine = ++latest.current;
    port.list().then((r) => mine === latest.current && setLoad(r)).catch(() => mine === latest.current && setLoad({ ok: false, code: 'unavailable' }));
  }, [port]);
  useEffect(() => {
    if (!allowed || gate !== 'ok') return;
    reload();
    return () => { latest.current += 1; };
  }, [allowed, gate, reload]);

  if (session.status !== 'ready') return null;
  if (!allowed) return <Alert tone="danger" title={t('noAccess.title')}>{t('noAccess.body')}</Alert>;
  if (gate !== 'ok') return <AuditGate state={gate} />;

  const body = () => {
    if (load === 'loading') return <LoadingMark label={t('loading')} />;
    if (!load.ok)
      return (
        <Alert tone="danger" title={t('error.title')}>
          <p>{te.has(load.code) ? te(load.code) : te('other')}</p>
          <Button variant="secondary" onClick={() => { setLoad('loading'); reload(); }}>{t('error.retry')}</Button>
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
                    <button type="button" className={styles.item} aria-current={d.id === selected ? 'true' : undefined} onClick={() => setSelected(d.id)}>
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
              <Button variant="ghost" className={styles.back} onClick={() => setSelected(null)}>{t('detail.back')}</Button>
              <PackDetail key={open.id} draft={open} me={load.me} port={port} locale={locale} onDone={() => reload()} />
            </>
          ) : (
            <p className={styles.note}>{t('detail.pick')}</p>
          )}
        </div>
      </div>
    );
  };

  return (
    <section className={styles.screen} aria-labelledby="packs-h">
      <h1 id="packs-h">{t('title')}</h1>
      <p>{t('intro')}</p>
      <Alert tone="info">{t('sampleNote')}</Alert>
      {body()}
    </section>
  );
}

'use client';

import { useEffect, useState, type ReactNode } from 'react';
import Link from 'next/link';
import { NextIntlClientProvider, useLocale, useMessages, useTranslations } from 'next-intl';
import { Alert, Badge, Button, Card, Spinner, Table } from '../../ui';
import { dayText, figureText, periodText } from '../../departments/format';
import { departmentMessages } from '../../departments/messages';
import type { DepartmentHome, DepartmentId, DepartmentsPort, HomeAnswer, HomeFigure, RecentRecord } from '../../departments/types';
import { textLang } from '../../chat/text';
import styles from './Departments.module.css';

const listHref = (entity: string) => `/records/${entity}/`;

/** Merges the department catalogue under `departments` on top of the app catalogue. */
export function DepartmentsMessages({ children }: { children: ReactNode }) {
  const locale = useLocale() as 'ar' | 'en';
  const outer = useMessages();
  return (
    <NextIntlClientProvider locale={locale} messages={{ ...outer, departments: departmentMessages[locale] }} timeZone="UTC">
      {children}
    </NextIntlClientProvider>
  );
}

/** A link to a record list when that list exists in this app, plain text when it does not (no dead links). */
function MaybeLink({ entity, linkable, children }: { entity: string; linkable: ReadonlyArray<string>; children: ReactNode }) {
  return linkable.includes(entity) ? <Link className={styles.link} href={listHref(entity)}>{children}</Link> : <span>{children}</span>;
}

/** One department's home: key figures, queues that need attention, quick starts and recent records. */
export function HomeView({ home, linkable }: { home: DepartmentHome; linkable: ReadonlyArray<string> }) {
  const t = useTranslations('departments');
  const locale = useLocale();
  const name = t(`names.${home.id}`);
  const label = (f: HomeFigure) => (t.has(f.label_key) ? t(f.label_key) : t('state.unknownLabel'));
  const basis = (f: HomeFigure) => ('period' in f.basis ? t('basis.period', { date: periodText(f.basis.period, locale) }) : t('basis.asOf', { date: dayText(f.basis.as_of, locale) }));
  const kind = (r: RecentRecord) => (t.has(`recent.entities.${r.entity}`) ? t(`recent.entities.${r.entity}`) : t('state.unknownKind'));
  const status = (r: RecentRecord) => (t.has(`recent.states.${r.state_key}`) ? t(`recent.states.${r.state_key}`) : t('state.unknownState'));
  const attn = home.attention.filter((a) => a.count > 0);
  return (
    <>
      <section className={styles.section} aria-labelledby={`${home.id}-figures`}>
        <h2 id={`${home.id}-figures`}>{t('sections.figures')}</h2>
        <ul className={styles.tiles}>
          {home.figures.map((f) => (
            <li key={f.metric_id}>
              <Card className={styles.tile}>
                <h3 className={styles.muted}>{label(f)}</h3>
                <p className={styles.figure}>
                  <bdi dir="ltr">
                    {f.currency ? <span className={styles.cur}>{f.currency}</span> : null}
                    {figureText(f.value, locale, 'latn')}
                  </bdi>
                </p>
                <p className={styles.muted}>{basis(f)}</p>
              </Card>
            </li>
          ))}
        </ul>
      </section>
      <section className={styles.section} aria-labelledby={`${home.id}-attention`}>
        <h2 id={`${home.id}-attention`}>{t('sections.attention')}</h2>
        {attn.length === 0 ? (
          <Alert tone="info" title={t('attention.empty')} />
        ) : (
          <ul className={styles.queue}>
            {attn.map((a) => (
              <li key={a.key}>
                <Card className={styles.queueRow}>
                  <span>
                    <MaybeLink entity={a.entity} linkable={linkable}>{t.has(`attention.items.${a.key}`) ? t(`attention.items.${a.key}`) : t('state.unknownLabel')}</MaybeLink>
                    <br />
                    <span className={styles.muted}>{t('attention.count', { count: a.count })}</span>
                  </span>
                  <Badge>{figureText(a.count, locale, 'latn')}</Badge>
                </Card>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section className={styles.section} aria-labelledby={`${home.id}-quick`}>
        <h2 id={`${home.id}-quick`}>{t('sections.quick')}</h2>
        <ul className={styles.actions}>
          {home.quick.map((q) => (
            <li key={q.key}>
              <MaybeLink entity={q.entity} linkable={linkable}>{t.has(`quick.${q.key}`) ? t(`quick.${q.key}`) : t('state.unknownLabel')}</MaybeLink>
            </li>
          ))}
        </ul>
      </section>
      <section className={styles.section} aria-labelledby={`${home.id}-recent`}>
        <h2 id={`${home.id}-recent`}>{t('sections.recent')}</h2>
        <Table
          caption={t('recent.caption', { name })}
          captionHidden
          columns={[
            { key: 'record', header: t('recent.record'), rowHeader: true, render: (r: RecentRecord) => <bdi lang={textLang(r.title)}>{r.title}</bdi> },
            { key: 'kind', header: t('recent.kind'), render: (r: RecentRecord) => kind(r) },
            { key: 'state', header: t('recent.state'), render: (r: RecentRecord) => status(r) },
          ]}
          rows={home.recent as unknown as Array<RecentRecord & Record<string, unknown>>}
          rowKey={(r) => `${r.entity}/${r.id}`}
          empty={t('recent.empty')}
        />
      </section>
    </>
  );
}

/** A rejected call (network error, timeout) becomes the plain network error, so the screen never stays on loading. */
export const loadHome = (port: DepartmentsPort, id: DepartmentId): Promise<HomeAnswer> =>
  port.home(id).catch((): HomeAnswer => ({ ok: false, code: 'network' }));

/** Null means the list could not be read. */
export const listDepartments = (port: DepartmentsPort): Promise<ReadonlyArray<DepartmentId> | null> =>
  port.list().catch(() => null);

type State = { kind: 'loading' } | { kind: 'ready'; home: DepartmentHome } | { kind: 'error'; code: string };

/**
 * Department home screens (WEB-025). Port-based: the caller's visible departments and one home come from the port;
 * figures are shown as given (money is a string) and only formatted. Links go to the WEB-023 record list screens.
 */
export function DepartmentsView(props: { port: DepartmentsPort; department?: DepartmentId; linkable?: ReadonlyArray<string>; notice?: string }) {
  const { port, department, linkable = [], notice } = props;
  const t = useTranslations('departments');
  const [ids, setIds] = useState<ReadonlyArray<DepartmentId> | null>(null);
  const [selected, setSelected] = useState<DepartmentId | null>(department ?? null);
  const [state, setState] = useState<State>({ kind: 'loading' });
  const [attempt, setAttempt] = useState(0);
  const [listFailed, setListFailed] = useState(false);
  const [listAttempt, setListAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    setListFailed(false);
    listDepartments(port).then((l) => {
      if (!live) return;
      if (l === null) { setListFailed(true); return; }
      setIds(l);
      setSelected((s) => s ?? l[0] ?? null);
    });
    return () => { live = false; };
  }, [port, listAttempt]);

  useEffect(() => {
    if (!selected) return;
    let live = true; // a late answer for an earlier choice must not replace the current one
    setState({ kind: 'loading' });
    loadHome(port, selected).then((a) => { if (live) setState(a.ok ? { kind: 'ready', home: a.home } : { kind: 'error', code: a.code }); });
    return () => { live = false; };
  }, [port, selected, attempt]);

  const body = () => {
    if (state.kind === 'loading') return <p role="status" className={styles.muted}><Spinner /> {t('state.loading')}</p>;
    if (state.kind === 'error') {
      const known = t.has(`errors.${state.code}`);
      return (
        <Alert tone="danger" title={t('errors.title')}>
          <p>{t(known ? `errors.${state.code}` : 'errors.other')}</p>
          <Button variant="secondary" onClick={() => setAttempt((n) => n + 1)}>{t('state.retry')}</Button>
        </Alert>
      );
    }
    return <HomeView home={state.home} linkable={linkable} />;
  };

  return (
    <section className={styles.page} aria-labelledby="departments-title">
      {notice ? <Alert tone="info" title={notice} /> : null}
      {listFailed ? (
        <Alert tone="danger" title={t('errors.title')}>
          <p>{t('listError')}</p>
          <Button variant="secondary" onClick={() => setListAttempt((n) => n + 1)}>{t('state.retry')}</Button>
        </Alert>
      ) : ids && ids.length === 0 ? (
        <Alert tone="info" title={t('empty')} />
      ) : (
        <>
          <div className={styles.title}>
            <h1 id="departments-title">{selected ? t(`names.${selected}`) : t('nav.label')}</h1>
            {selected ? <p className={styles.muted}>{t(`intro.${selected}`)}</p> : null}
          </div>
          <nav aria-label={t('nav.label')}>
            <ul className={styles.tabs}>
              {(ids ?? []).map((id) => (
                <li key={id}>
                  <Link className={styles.tab} href={`/departments/${id}/`} aria-current={id === selected ? 'page' : undefined} onClick={() => setSelected(id)}>
                    {t(`names.${id}`)}
                  </Link>
                </li>
              ))}
            </ul>
          </nav>
          <div aria-live="polite">{body()}</div>
        </>
      )}
    </section>
  );
}

'use client';

import { useEffect, useRef, useState, type ReactNode } from 'react';
import Link from 'next/link';
import { NextIntlClientProvider, useLocale, useMessages, useTranslations } from 'next-intl';
import { Alert, Button, Card, Spinner, Table, VisuallyHidden } from '../../ui';
import { failureOf, useCooldown, type ListFailure } from '../../lib/liveData';
import { RetryButton } from '../RetryButton';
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
export function HomeView({ home, linkable, beside }: { home: DepartmentHome; linkable: ReadonlyArray<string>; /** WEB-062: said under a figure. */ beside?: (f: HomeFigure) => ReactNode }) {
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
        <h2 className={styles.subTitle} id={`${home.id}-figures`}>{t('sections.figures')}</h2>
        <ul className={styles.tiles}>
          {home.figures.map((f) => (
            <li key={f.metric_id}>
              <Card className={styles.tile}>
                <h3 className={styles.tileLabel}>{label(f)}</h3>
                <p className={styles.figure}>
                  <bdi dir="ltr">
                    {f.currency ? <span className={styles.cur}>{f.currency}</span> : null}
                    {figureText(f.value, locale, 'latn')}
                  </bdi>
                </p>
                {beside?.(f)}
                <p className={styles.muted}>{basis(f)}</p>
              </Card>
            </li>
          ))}
        </ul>
      </section>
      <section className={styles.section} aria-labelledby={`${home.id}-attention`}>
        <h2 className={styles.subTitle} id={`${home.id}-attention`}>{t('sections.attention')}</h2>
        {attn.length === 0 ? (
          <Alert tone="info" title={t('attention.empty')} />
        ) : (
          <ul className={styles.queue}>
            {attn.map((a) => (
              <li key={a.key} className={styles.queueRow}>
                <MaybeLink entity={a.entity} linkable={linkable}>{t.has(`attention.items.${a.key}`) ? t(`attention.items.${a.key}`) : t('state.unknownLabel')}</MaybeLink>
                <span className={styles.muted}>{t('attention.count', { count: a.count })}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section className={styles.section} aria-labelledby={`${home.id}-quick`}>
        <h2 className={styles.subTitle} id={`${home.id}-quick`}>{t('sections.quick')}</h2>
        <ul className={styles.actions}>
          {home.quick.map((q) => (
            <li key={q.key}>
              <MaybeLink entity={q.entity} linkable={linkable}>{t.has(`quick.${q.key}`) ? t(`quick.${q.key}`) : t('state.unknownLabel')}</MaybeLink>
            </li>
          ))}
        </ul>
      </section>
      <section className={styles.section} aria-labelledby={`${home.id}-recent`}>
        <h2 className={styles.subTitle} id={`${home.id}-recent`}>{t('sections.recent')}</h2>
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

/** Null means the list could not be read; `onFail` gets the reason (code and wait). */
export const listDepartments = (port: DepartmentsPort, onFail?: (f: ListFailure) => void): Promise<ReadonlyArray<DepartmentId> | null> =>
  port.list().catch((e: unknown) => { onFail?.(failureOf(e)); return null; });

type State = { kind: 'loading' } | { kind: 'ready'; home: DepartmentHome } | { kind: 'error'; code: string; retryAfter?: number };

/**
 * Department home screens (WEB-025). Port-based: the caller's visible departments and one home come from the port;
 * figures are shown as given (money is a string) and only formatted. Links go to the WEB-023 record list screens.
 */
export function DepartmentsView(props: { port: DepartmentsPort; department?: DepartmentId; linkable?: ReadonlyArray<string>; notice?: ReactNode; after?: (home: DepartmentHome) => ReactNode; beside?: (home: DepartmentHome, f: HomeFigure) => ReactNode }) {
  const { port, department, linkable = [], notice, after, beside } = props;
  const t = useTranslations('departments');
  const [ids, setIds] = useState<ReadonlyArray<DepartmentId> | null>(null);
  const [selected, setSelected] = useState<DepartmentId | null>(department ?? null);
  const [state, setState] = useState<State>({ kind: 'loading' });
  const [attempt, setAttempt] = useState(0);
  const [listFailed, setListFailed] = useState<ListFailure | null>(null);
  const [listAttempt, setListAttempt] = useState(0);
  const [refreshed, setRefreshed] = useState(false);
  const byRefresh = useRef(false); // the next read follows a Refresh click

  useEffect(() => {
    let live = true;
    setListFailed(null);
    let why: ListFailure = { code: 'network' };
    listDepartments(port, (f) => { why = f; }).then((l) => {
      if (!live) return;
      if (l === null) { setListFailed(why); return; }
      setIds(l);
      setSelected((s) => s ?? l[0] ?? null);
    });
    return () => { live = false; };
  }, [port, listAttempt]);

  useEffect(() => {
    if (!selected) return;
    let live = true; // a late answer for an earlier choice must not replace the current one
    setState({ kind: 'loading' });
    setRefreshed(false);
    const asked = byRefresh.current; // this read follows a Refresh click
    byRefresh.current = false;
    loadHome(port, selected).then((a) => {
      if (!live) return;
      setState(a.ok ? { kind: 'ready', home: a.home } : { kind: 'error', code: a.code, retryAfter: a.retryAfter });
      setRefreshed(a.ok && asked);
    });
    return () => { live = false; };
  }, [port, selected, attempt]);

  // After a rate limit, Refresh waits out the Retry-After as the Retry button does.
  const wait = useCooldown(state.kind === 'error' ? state.retryAfter : undefined);
  const busy = state.kind === 'loading' || !selected || (state.kind === 'error' && wait > 0);

  const body = () => {
    if (state.kind === 'loading') return <p role="status" data-page-state="loading" className={styles.muted}><Spinner /> {t('state.loading')}</p>;
    if (state.kind === 'error') {
      const known = t.has(`errors.${state.code}`);
      return (
        <Alert tone="danger" title={t('errors.title')}>
          <span hidden data-page-state="error" />
          <p>{t(known ? `errors.${state.code}` : 'errors.other')}</p>
          <RetryButton ns="departments" className={styles.muted} wait={state.retryAfter} onClick={() => setAttempt((n) => n + 1)} />
        </Alert>
      );
    }
    const { home } = state;
    return (
      <>
        <HomeView home={home} linkable={linkable} beside={beside && ((f) => beside(home, f))} />
        {after?.(home)}
      </>
    );
  };

  return (
    <section className={styles.page} aria-labelledby="departments-title">
      {typeof notice === 'string' ? notice && <Alert tone="info" title={notice} /> : notice}
      {listFailed ? (
        <Alert tone="danger" title={t('errors.title')}>
          <span hidden data-page-state="error" />
          <p>{t(listFailed.code === 'rate_limited' || listFailed.code === 'bad_request' ? `errors.${listFailed.code}` : 'listError')}</p>
          <RetryButton ns="departments" className={styles.muted} wait={listFailed.retryAfter} onClick={() => setListAttempt((n) => n + 1)} />
        </Alert>
      ) : ids && ids.length === 0 ? (
        <Alert tone="info" title={t('empty')} />
      ) : (
        <>
          <div className={styles.title}>
            <h1 id="departments-title" className={styles.heading}>{selected ? t(`names.${selected}`) : t('nav.label')}</h1>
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
          <div className={styles.body} aria-live="polite">
            {/* No stream surface for these figures yet: read again on demand (ADR-0126 item 11). */}
            {/* aria-disabled, not disabled: a native disabled button drops keyboard focus to the page. */}
            <div>
              <Button
                variant="secondary"
                aria-disabled={busy}
                onClick={() => {
                  if (busy) return;
                  byRefresh.current = true;
                  setAttempt((n) => n + 1);
                }}
              >
                {t('controls.refresh')}
              </Button>
            </div>
            {body()}
            {refreshed ? <VisuallyHidden role="status">{t('state.refreshed')}</VisuallyHidden> : null}
          </div>
        </>
      )}
    </section>
  );
}

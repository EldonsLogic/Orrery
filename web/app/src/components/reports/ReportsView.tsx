'use client';

import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { NextIntlClientProvider, useLocale, useMessages, useTranslations } from 'next-intl';
import { Alert, Button, Card, Select, Spinner, Table, VisuallyHidden } from '../../ui';
import { onlineDemo } from '../../lib/live';
import { failureOf, useCooldown, type ListFailure } from '../../lib/liveData';
import { RetryButton as Retry } from '../RetryButton';
import { dayText, figureText, periodText } from '../../reports/format';
import { fixtureCurrency, fixturePeriods } from '../../reports/fixture';
import { reportMessages } from '../../reports/messages';
import type { Loc, PeriodOption, ReportDefinition, ReportParams, ReportResult, ReportsPort, ResultRow, RunAnswer } from '../../reports/types';
import styles from './Reports.module.css';

const isolate = (v: string): string => `⁨${v}⁩`; // untrusted text must not reorder what is around it

/** Merges the report catalogue under `reports` on top of the app catalogue. */
export function ReportsMessages({ children }: { children: ReactNode }) {
  const locale = useLocale() as 'ar' | 'en';
  const outer = useMessages();
  return (
    <NextIntlClientProvider locale={locale} messages={{ ...outer, reports: reportMessages[locale] }} timeZone="UTC">
      {children}
    </NextIntlClientProvider>
  );
}

/** One computed result: key-figure tiles for dashboards and non-table displays, a table for the rest. */
export function ResultView({ result: res, kind, beside }: { result: ReportResult; kind: ReportDefinition['kind']; /** WEB-062: said under a figure. */ beside?: (row: ResultRow) => ReactNode }) {
  const t = useTranslations('reports');
  const locale = useLocale();
  const name = (l: Loc) => isolate(locale === 'ar' ? l.ar || l.en : l.en || l.ar);
  const label = (r: ResultRow) => (t.has(r.label_key) ? t(r.label_key) : t('state.unknownLabel'));
  const money = (r: ResultRow) => (
    <bdi dir="ltr">
      {r.currency ? <span className={styles.cur}>{r.currency}</span> : null}
      {figureText(r.value, locale, 'latn')}
    </bdi>
  );
  const basis = (r: ResultRow) => (r.params.period ? t('basis.period', { date: periodText(r.params.period, locale) }) : r.params.as_of ? t('basis.asOf', { date: dayText(r.params.as_of, locale) }) : '');

  const tiles = res.rows.filter((r) => kind === 'dashboard' || r.display !== 'table');
  const tableRows = res.rows.filter((r) => !tiles.includes(r));
  return (
    <>
      {res.branch ? <p>{t('branch', { name: name(res.branch) })}</p> : null}
      {tiles.length > 0 && (
        <section aria-label={t('kpi.group')}>
          <ul className={styles.tiles}>
            {tiles.map((r) => (
              <li key={r.metric_id}>
                <Card className={styles.tile}>
                  <h3 className={styles.tileLabel}>{label(r)}</h3>
                  <p className={styles.figure}>{money(r)}</p>
                  {beside?.(r)}
                  <p className={styles.muted}>{basis(r)}</p>
                </Card>
              </li>
            ))}
          </ul>
        </section>
      )}
      {tableRows.length > 0 && (
        <Table
          caption={t('table.caption', { name: name(res.labels) })}
          columns={[
            { key: 'metric', header: t('table.metric'), rowHeader: true, wrap: true, render: (r: ResultRow) => <>{label(r)}<span className={styles.rowBasis}>{basis(r)}</span></> },
            { key: 'value', header: t('table.value'), numeric: true, render: (r: ResultRow) => <>{money(r)}{beside?.(r)}</> },
            { key: 'basis', header: t('table.basis'), className: styles.basisColumn, render: (r: ResultRow) => basis(r) },
          ]}
          rows={tableRows as unknown as Array<ResultRow & Record<string, unknown>>}
          rowKey={(r) => r.metric_id}
        />
      )}
    </>
  );
}

/** A rejected call (network error, timeout) becomes the plain network error, so the screen never stays on loading. */
export const runReport = (port: ReportsPort, id: string, params: ReportParams): Promise<RunAnswer> =>
  port.run(id, params).catch((): RunAnswer => ({ ok: false, code: 'network' }));

/** The retry button of the reports catalogue: see `components/RetryButton.tsx`. */
export const RetryButton = (props: { wait?: number; onClick: () => void }) => <Retry ns="reports" className={styles.muted} {...props} />;

/** Null means the list could not be read; `onFail` gets the reason (code and wait), `onCut` hears that there are more. */
export const listReports = (port: ReportsPort, onFail?: (f: ListFailure) => void, onCut?: () => void): Promise<ReadonlyArray<ReportDefinition> | null> =>
  port.list(onCut).catch((e: unknown) => { onFail?.(failureOf(e)); return null; });

/** Moves the page to the chosen report's name, unless the stylesheet hides it there because the report is beside the list. */
function moveTo(el: HTMLElement | null) {
  if (!el || getComputedStyle(el).display === 'none') return;
  el.focus({ preventScroll: true });
  el.scrollIntoView({ block: 'start', behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
}

type State = { kind: 'loading' } | { kind: 'ready'; result: ReportResult } | { kind: 'error'; code: string; retryAfter?: number };

/**
 * Reports and dashboards (WEB-006) over the OPR-008 report builder's view model. Port-based: every figure is read from
 * the result as given (money is a string) and only formatted for display. Report labels come from a model, so they are
 * plain text children. Line, bar and pie metrics have a single value in v0 (no dimensions), so they show as key figures.
 */
export function ReportsView(props: { port: ReportsPort; periods?: ReadonlyArray<PeriodOption>; currency?: string; notice?: ReactNode; after?: (result: ReportResult) => ReactNode; beside?: (result: ReportResult, row: ResultRow) => ReactNode; /** WEB-062: the class of a heading that names the chosen report where it stands under the list; a choice moves the page there. */ chosen?: string }) {
  const { port, periods = fixturePeriods, currency = fixtureCurrency, notice, after, beside, chosen } = props;
  const t = useTranslations('reports');
  const locale = useLocale();
  const [defs, setDefs] = useState<ReadonlyArray<ReportDefinition> | null>(null);
  const [cut, setCut] = useState(false); // the company has more reports than the list holds
  const [selected, setSelected] = useState<string | null>(null);
  const [period, setPeriod] = useState(periods[0]?.period ?? '');
  const [state, setState] = useState<State>({ kind: 'loading' });
  const [attempt, setAttempt] = useState(0);
  const [listFailed, setListFailed] = useState<ListFailure | null>(null);
  const [listAttempt, setListAttempt] = useState(0);
  const [refreshed, setRefreshed] = useState(false);
  const byRefresh = useRef(false); // the next read follows a Refresh click
  const byChoice = useRef(false); // the next answer is to a report picked in the list
  const heading = useRef<HTMLHeadingElement>(null);
  const periodId = useId();

  useEffect(() => {
    let live = true;
    setListFailed(null);
    let why: ListFailure = { code: 'network' };
    let more = false;
    listReports(port, (f) => { why = f; }, () => { more = true; }).then((d) => {
      if (!live) return;
      if (d === null) { setListFailed(why); return; }
      setDefs(d);
      setCut(more);
      setSelected((s) => s ?? d[0]?.id ?? null);
    });
    return () => { live = false; };
  }, [port, listAttempt]);

  useEffect(() => {
    const p = periods.find((x) => x.period === period) ?? periods[0];
    if (!selected || !p) return;
    let live = true; // a late answer for an earlier choice must not replace the current one
    setState({ kind: 'loading' });
    setRefreshed(false);
    const asked = byRefresh.current; // this read follows a Refresh click
    byRefresh.current = false;
    runReport(port, selected, { period: p.period, as_of: p.as_of, currency }).then((a) => {
      if (!live) return;
      setState(a.ok ? { kind: 'ready', result: a.result } : { kind: 'error', code: a.code, retryAfter: a.retryAfter });
      setRefreshed(a.ok && asked);
    });
    return () => { live = false; };
  }, [port, selected, period, periods, currency, attempt]);

  // Only once the answer is there: until then the page may be too short to move.
  useEffect(() => {
    if (state.kind === 'loading' || !byChoice.current) return;
    byChoice.current = false;
    moveTo(heading.current);
  }, [state]);

  // After a rate limit, Refresh waits out the Retry-After as the Retry button does.
  const wait = useCooldown(state.kind === 'error' ? state.retryAfter : undefined);
  const busy = (state.kind === 'loading' && periods.length > 0) || !selected || (state.kind === 'error' && wait > 0);
  const name = (l: Loc) => isolate(locale === 'ar' ? l.ar || l.en : l.en || l.ar);
  const current = defs?.find((d) => d.id === selected);
  const choose = (id: string) => {
    if (id === selected) return moveTo(heading.current); // nothing is read again
    byChoice.current = true;
    setSelected(id);
  };

  const body = () => {
    if (periods.length === 0) return <Alert tone="info" title={t('state.noPeriods')} />;
    if (state.kind === 'loading') return <p role="status" data-page-state="loading" className={styles.muted}><Spinner /> {t('state.loading')}</p>;
    if (state.kind === 'error') {
      const known = t.has(`errors.${state.code}`);
      return (
        <Alert tone="danger" title={t('errors.title')}>
          <span hidden data-page-state="error" />
          <p>{t(known ? `errors.${state.code}` : 'errors.other')}</p>
          <RetryButton wait={state.retryAfter} onClick={() => setAttempt((n) => n + 1)} />
        </Alert>
      );
    }
    const { result } = state;
    return <ResultView result={result} kind={defs?.find((d) => d.id === result.report_id)?.kind ?? 'report'} beside={beside && ((r) => beside(result, r))} />;
  };

  return (
    <section className={styles.page} aria-labelledby="reports-title">
      {typeof notice === 'string' ? notice && <Alert tone="info" title={notice} /> : notice}
      <div className={styles.title}>
        <h1 id="reports-title" className={styles.heading}>{t('title')}</h1>
        {/* It speaks of the visitor's own records; the online demo shows a sample company's (WEB-062). */}
        {onlineDemo() ? null : <p className={styles.muted}>{t('intro')}</p>}
      </div>
      {listFailed ? (
        <Alert tone="danger" title={t('errors.title')}>
          <span hidden data-page-state="error" />
          <p>{t(listFailed.code === 'rate_limited' || listFailed.code === 'bad_request' ? `errors.${listFailed.code}` : 'list.error')}</p>
          <RetryButton wait={listFailed.retryAfter} onClick={() => setListAttempt((n) => n + 1)} />
        </Alert>
      ) : defs && defs.length === 0 ? (
        <Alert tone="info" title={t('list.empty')} />
      ) : (
        <div className={styles.layout}>
          <nav aria-label={t('list.label')}>
            {cut && defs ? <p className={styles.muted}>{t('list.cut', { shown: defs.length })}</p> : null}
            <ul className={styles.list}>
              {(defs ?? []).map((d) => (
                <li key={d.id}>
                  <button type="button" className={styles.pick} aria-current={d.id === selected} onClick={() => choose(d.id)}>
                    <span className={styles.pickName}>{name(d.labels)}</span>
                    <span className={styles.kind}>{t(`list.kind.${d.kind}`)}</span>
                  </button>
                </li>
              ))}
            </ul>
          </nav>
          {chosen && current ? <h2 ref={heading} tabIndex={-1} className={chosen}>{name(current.labels)}</h2> : null}
          <div className={styles.main} aria-live="polite">
            <div className={styles.head}>
              <Select id={periodId} label={t('controls.period')} value={period} onChange={(e) => setPeriod(e.target.value)}>
                {periods.map((p) => <option key={p.period} value={p.period}>{periodText(p.period, locale)}</option>)}
              </Select>
              {/* No stream surface for these figures yet (contract report-routes.md section 6): read again on demand. */}
              {/* aria-disabled, not disabled: a native disabled button drops keyboard focus to the page. */}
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
            {state.kind === 'ready' ? after?.(state.result) : null}
            {refreshed ? <VisuallyHidden role="status">{t('state.refreshed')}</VisuallyHidden> : null}
          </div>
        </div>
      )}
    </section>
  );
}

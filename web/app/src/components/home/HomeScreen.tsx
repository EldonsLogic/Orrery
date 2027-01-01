'use client';

import { useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import Link from 'next/link';
import type { Locale } from '../../i18n';
import { Badge, Button, Card, Icon, Mark } from '../../ui';
import { cx } from '../../ui/cx';
import button from '../../ui/Button.module.css';
import { formatNumber, type NumberingSystem } from '../../lib/format';
import { onlineDemo } from '../../lib/live';
import { PracticeState } from '../../home/PracticeState';
import { OwedSum } from '../practice/OwedSum';
import { BrokenPart, GoTo, PracticeNotice } from '../practice/PracticeParts';
import type { Cash } from '../../home/practiceParts';
import { figureText, periodText } from '../../reports/format';
import { ProgressMarks } from '../marks/ProgressMarks';
import { StatusMark } from '../marks/StatusMark';
import { LoadingMark } from '../marks/LoadingMark';
import { InlineAskContext } from '../shell/inlineAsk';
import { PHONE_QUERY, useMedia } from '../../lib/useMedia';
import type { Activity, HomeOverview, Kpi, Money, TodayFacts } from '../../home/types';
import styles from './Home.module.css';

// One digit system per view, from the company's number-system setting (CMP-023), and the currency code as a small muted
// label beside the figure. Plural counts pass a pre-formatted {n}: ICU's # ignores the numbering system.
const brand = (c: ReactNode) => <bdi>{c}</bdi>;
// Document numbers never break at their hyphen (non-breaking hyphen), in either direction.
const keep = (ref: string) => ref.replace(/-/g, '‑');
const FIRST = 5; // of what waits in the practice company; the approvals page lists all of it
const GO = [['/approvals/', 'approvals'], ['/notifications/', 'notifications'], ['/records/', 'records'], ['/ask/', 'ask'], ['/reminders/', 'reminders']] as const;

/** The exact amount: text as given, a number with the decimals its currency has. */
const exact = ({ amount, currency }: Money) =>
  typeof amount === 'string' ? amount : amount.toFixed(new Intl.NumberFormat('en', { style: 'currency', currency }).resolvedOptions().maximumFractionDigits);

function Amount({ value, locale, ns, className }: { value: Money; locale: Locale; ns: NumberingSystem; className?: string }) {
  const t = useTranslations('home.currency');
  const figure = <bdi className={styles.figure}>{figureText(exact(value), locale, ns)}</bdi>;
  const currency = <span className={styles.currency}>{t.has(value.currency) ? t(value.currency) : value.currency}</span>;
  // The currency stands before the figure in English and after it in Arabic (docs/brand/11-v1.1-additions.md, amount field).
  return <span className={cx(styles.amount, className)}>{locale === 'ar' ? <>{figure}{currency}</> : <>{currency}{figure}</>}</span>;
}

/** Six month-ends, no axes, low emphasis. Decorative: the figure and the change beside it carry the meaning. SVG coordinates never mirror, so time runs left to right in both languages. */
export function Sparkline({ values }: { values: ReadonlyArray<number> }) {
  // A line needs two points; a new company with one month-end (or none) gets no sparkline rather than NaN coordinates.
  if (values.length < 2) return null;
  const w = 96;
  const h = 32;
  const min = Math.min(...values);
  const span = Math.max(...values) - min || 1;
  const pts = values.map((v, i) => `${((i / (values.length - 1)) * w).toFixed(1)},${(h - 2 - ((v - min) / span) * (h - 4)).toFixed(1)}`);
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className={styles.spark} aria-hidden="true" focusable="false">
      <polyline points={pts.join(' ')} fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

function KpiTile({ kpi, locale, ns, label, entered = false }: { kpi: Kpi; locale: Locale; ns: NumberingSystem; label?: string; /** Something waits, so an amount here may not be all of it. */ entered?: boolean }) {
  const t = useTranslations('home.kpis');
  const tp = useTranslations('practiceHome');
  const up = (kpi.change ?? 0) >= 0;
  return (
    <li className={styles.tile}>
      <div className={styles.tileHead}>
        <span className={styles.tileLabel}>{label ?? t(kpi.id)}</span>
        {kpi.trend ? <Sparkline values={kpi.trend} /> : null}
      </div>
      <div className={styles.tileValue}>
        {'count' in kpi.value ? (
          <span className={styles.kpiValue}>
            <bdi className={styles.figure}>{formatNumber(locale, kpi.value.count, ns)}</bdi>
          </span>
        ) : (
          <Amount value={kpi.value} locale={locale} ns={ns} className={styles.kpiValue} />
        )}
        {kpi.waiting || (entered && !('count' in kpi.value)) ? <span className={cx(styles.caption, styles.under)}>{tp('entered')}</span> : null}
      </div>
      {kpi.waiting ? (
        <div className={styles.tileValue}>
          <Amount value={kpi.waiting} locale={locale} ns={ns} className={styles.kpiValue} />
          <span className={cx(styles.caption, styles.under)}>
            <Icon name="statusWaiting" /> {tp('kpis.waiting')}
          </span>
        </div>
      ) : null}
      <div className={styles.tileFoot}>
        {kpi.change !== undefined ? (
          <>
            <Badge tone={up ? 'success' : 'danger'} icon={<Icon name={up ? 'arrowUp' : 'arrowDown'} />}>
              {t(up ? 'up' : 'down', { value: formatNumber(locale, Math.abs(kpi.change), ns) })}
            </Badge>
            <span className={styles.caption}>{t('vsLast')}</span>
          </>
        ) : null}
        {kpi.overdue && kpi.overdue !== 'broken' ? (
          <Badge tone="warning" icon={<Icon name="warning" />}>
            {t('overdue', { count: formatNumber(locale, kpi.overdue, ns) })}
          </Badge>
        ) : null}
        {kpi.oldestDays ? <span className={styles.caption}>{t('oldest', { days: kpi.oldestDays, n: formatNumber(locale, kpi.oldestDays, ns) })}</span> : null}
      </div>
      {kpi.after && kpi.after !== 'broken' && !('count' in kpi.value) ? (
        <OwedSum owed={kpi.after} className={styles.caption} amount={(v) => <bdi className={styles.figure}>{figureText(v, locale, ns)}</bdi>} />
      ) : null}
      {kpi.overdue === 'broken' || kpi.after === 'broken' ? <BrokenPart /> : null}
    </li>
  );
}

/** WEB-062: the money of the practice company: bank and cash together and apart, and what payments that wait would move. */
function CashCard({ cash, locale, ns }: { cash: Cash; locale: Locale; ns: NumberingSystem }) {
  const t = useTranslations('practiceHome');
  const lines = [['total', cash.value], ['bank', cash.bank], ['cash', cash.cash], ['in', cash.waiting?.in], ['out', cash.waiting?.out]] as const;
  return (
    <Card as="section" aria-labelledby="cash-title" className={styles.panel}>
      <h2 id="cash-title" className={styles.sectionTitle}>
        {t('cash.title')}
      </h2>
      <dl className={styles.facts}>
        {lines.map(([k, value]) =>
          value ? (
            <div key={k} className={styles.fact}>
              <dt>
                <span>
                  {k === 'in' || k === 'out' ? <Icon name="statusWaiting" /> : null} {t(`cash.${k}`)}
                </span>
              </dt>
              <dd>
                <Amount value={value} locale={locale} ns={ns} />
              </dd>
            </div>
          ) : null,
        )}
      </dl>
      {cash.madeUp ? <p className={styles.caption}>{t('cashMadeUp')}</p> : null}
    </Card>
  );
}

function Today({ facts, locale, ns }: { facts: TodayFacts; locale: Locale; ns: NumberingSystem }) {
  const t = useTranslations('home.today');
  return (
    <Card as="section" aria-labelledby="today-title" className={styles.panel}>
      <h2 id="today-title" className={styles.sectionTitle}>
        {t('title')}
      </h2>
      <dl className={styles.facts}>
        <div className={styles.fact}>
          <dt>{t('deliveries')}</dt>
          <dd>
            <bdi className={cx(styles.figure, styles.factFigure)}>{formatNumber(locale, facts.deliveries, ns)}</bdi>
          </dd>
        </div>
        {(['collections', 'payments'] as const).map((k) => (
          <div key={k} className={styles.fact}>
            <dt>
              {t(k)}
              <span className={styles.factNote}>{t('count', { count: facts[k].count, n: formatNumber(locale, facts[k].count, ns) })}</span>
            </dt>
            <dd>
              <Amount value={facts[k]} locale={locale} ns={ns} className={styles.factFigure} />
            </dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}

const dayKey = (iso: string) => iso.slice(0, 10);
const dayBefore = (day: string) => dayKey(new Date(Date.parse(`${day}T00:00:00Z`) - 86_400_000).toISOString());

function ActivityList({ items, asOf, locale, ns }: { items: ReadonlyArray<Activity>; asOf: string; locale: Locale; ns: NumberingSystem }) {
  const t = useTranslations('home.activity');
  const time = new Intl.DateTimeFormat(locale, { hour: '2-digit', minute: '2-digit', hourCycle: 'h23', numberingSystem: ns, timeZone: 'UTC' } as Intl.DateTimeFormatOptions);
  const date = new Intl.DateTimeFormat(locale, { weekday: 'long', day: 'numeric', month: 'long', calendar: 'gregory', numberingSystem: ns, timeZone: 'UTC' } as Intl.DateTimeFormatOptions);
  const days = [...new Set(items.map((a) => dayKey(a.at)))];
  // Today and yesterday by word; any earlier day by its date, so headings never repeat.
  const heading = (day: string) => (day === asOf ? t('today') : day === dayBefore(asOf) ? t('yesterday') : date.format(new Date(`${day}T00:00:00Z`)));
  return (
    <Card as="section" aria-labelledby="activity-title" className={styles.panel}>
      <h2 id="activity-title" className={styles.sectionTitle}>
        {t('title')}
      </h2>
      {days.map((day) => (
        <div key={day} className={styles.day}>
          <h3 className={styles.dayHeading}>{heading(day)}</h3>
          <ol className={styles.feed}>
            {items
              .filter((a) => dayKey(a.at) === day)
              .map((a) => (
                <li key={a.id} className={styles.feedItem}>
                  <time dateTime={a.at} className={styles.time}>
                    {time.format(new Date(a.at))}
                  </time>
                  <span className={styles.feedText}>
                    <span>{t.rich(`kind.${a.kind}`, { brand, ref: keep(a.ref ?? ''), party: a.party?.[locale] ?? '', count: a.count ?? 0, n: formatNumber(locale, a.count ?? 0, ns) })}</span>
                    {a.amount ? <Amount value={a.amount} locale={locale} ns={ns} /> : null}
                  </span>
                </li>
              ))}
          </ol>
        </div>
      ))}
    </Card>
  );
}

/** The owner's home: greeting, Ask Seshna, the build journey if not live, the month's figures, approvals, today and activity. */
export function HomeScreen({ data, loading = false, company, person }: { data: HomeOverview | null; loading?: boolean; company: string; person: string }) {
  const t = useTranslations('home');
  const tg = useTranslations('shell.group');
  const tp = useTranslations('practiceHome');
  // The online judge demo shows a sample company (WEB-062): nothing is live, nothing can be asked about its records and
  // nothing waits for a real decision.
  const demo = onlineDemo();
  const tc = useTranslations('chat.suggestions.owner');
  const locale = useLocale() as Locale;
  const [question, setQuestion] = useState('');
  const phone = useMedia(PHONE_QUERY);
  const ask = useRef<HTMLFormElement>(null);
  const reportInlineAsk = useContext(InlineAskContext);
  // While the inline Ask field is on screen the phone dock would only repeat it, so the shell hides the dock.
  useEffect(() => {
    const el = ask.current;
    if (!el || typeof IntersectionObserver === 'undefined') return;
    const io = new IntersectionObserver(([entry]) => reportInlineAsk(Boolean(entry?.isIntersecting)));
    io.observe(el);
    return () => {
      io.disconnect();
      reportInlineAsk(false);
    };
  }, [reportInlineAsk]);
  const live = data?.buildState === 'live';
  const ns: NumberingSystem = data?.numberSystem === 'eastern_arabic' ? 'arab' : 'latn';
  const practice = data?.practice;
  const mine = practice?.state === 'ready' ? practice : null;
  const practiceLabel = (id: Kpi['id']) =>
    mine ? tp(`kpis.${id === 'sales_month' ? (mine.vat ? 'salesNet' : 'sales') : id === 'receivables' ? (mine.vat ? 'receivablesVat' : 'receivables') : 'waiting'}`) : undefined;
  // The count on the tile is what waits; the list may hold fewer, and only a count of zero says that nothing waits.
  const waiting = data?.kpis.find((k) => k.id === 'awaiting_approval')?.value;
  const waitingCount = waiting && 'count' in waiting ? waiting.count : 0;
  const date = mine
    ? tp('month', { month: periodText(mine.period, locale) })
    : data && !practice
    ? new Intl.DateTimeFormat(locale, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', calendar: 'gregory', numberingSystem: ns, timeZone: 'UTC' } as Intl.DateTimeFormatOptions).format(new Date(`${data.asOf}T00:00:00Z`))
    : null;

  return (
    <section aria-labelledby="home-title" className={styles.home}>
      <div className={styles.hero}>
        <header className={styles.header}>
          <p className={styles.eyebrow}>
            {company ? <span>{company}</span> : null}
            {date ? (
              <>
                {company ? <span aria-hidden="true" className={styles.sep} /> : null}
                <span>{date}</span>
              </>
            ) : null}
          </p>
          <div className={styles.titleRow}>
            <h1 id="home-title" className={styles.title}>
              {practice ? tp('welcome') : person ? t('greeting', { name: person }) : tg('welcome')}
            </h1>
            {data && !demo && !practice ? (
              <Badge tone={live ? 'success' : 'neutral'} icon={<Mark upper="solid" lower={live ? 'solid' : 'outline'} size={16} />}>
                {t(live ? 'status.live' : 'status.simulating')}
              </Badge>
            ) : null}
          </div>
        </header>

        {/* The chat screen owns the conversation; this entry takes the owner there. The input has no name, so the question
            never lands in the URL. Handing it to the chat composer is a follow-up (WEB-026 composer). */}
        {demo ? null : (
          <form ref={ask} className={styles.ask} action="/chat/" method="get" role="search" aria-labelledby="ask-title">
            <label id="ask-title" htmlFor="ask-input" className={styles.askLabel}>
              <Mark tone="accent" upper="solid" lower="outline" size={20} />
              <span>{t.rich('ask.title', { brand })}</span>
            </label>
            <div className={styles.askField}>
              <input id="ask-input" className={styles.askInput} value={question} onChange={(e) => setQuestion(e.target.value)} placeholder={t(phone ? 'ask.placeholderShort' : 'ask.placeholder')} autoComplete="off" />
              <Button type="submit" className={styles.askButton}>
                <span>{t('ask.submit')}</span>
                <Icon name="arrowUp" />
              </Button>
            </div>
            <ul className={styles.chips} aria-label={t('ask.suggestions')}>
              {(['cash', 'approvals', 'sales'] as const).map((k) => (
                <li key={k}>
                  <Link href="/chat/" className={styles.chip}>
                    {tc(k)}
                  </Link>
                </li>
              ))}
            </ul>
            <p className={styles.caption}>{t.rich('ask.hint', { brand })}</p>
          </form>
        )}
      </div>

      {practice && practice.state !== 'ready' ? (
        <PracticeState state={practice.state === 'refused' ? { kind: 'refused', message: practice.message, again: practice.again } : { kind: practice.state }} retry={() => window.location.reload()} />
      ) : null}
      {mine && !data?.waitingClosed ? <PracticeNotice count={mine.waiting} sales={data?.kpis.find((k) => k.id === 'sales_month')?.waiting} vat={mine.vat} /> : null}

      {data && !live && !practice ? (
        <Card as="section" aria-labelledby="journey-title" className={styles.journey}>
          <h2 id="journey-title" className={styles.sectionTitle}>
            {t('journey.title')}
          </h2>
          <ProgressMarks buildState={data.buildState} />
          <p className={styles.body}>{t.rich('journey.body', { brand })}</p>
          <Link href="/blueprint/" className={styles.textLink}>
            {t('journey.action')}
          </Link>
        </Card>
      ) : null}

      {data && data.kpis.length > 0 ? (
        <section aria-labelledby="kpi-title">
          <div className={styles.sectionHead}>
            <h2 id="kpi-title" className={styles.sectionTitle}>
              {mine ? tp('month', { month: periodText(mine.period, locale) }) : t('kpis.title')}
            </h2>
            {data.simulated && !mine ? <span className={styles.caption}>{t('kpis.simulated')}</span> : null}
          </div>
          {/* The practice company's three stand under each other on a phone, so nothing scrolls and nothing takes the keyboard. */}
          <ul role="list" className={cx(styles.tiles, mine && styles.stacked)} tabIndex={mine ? undefined : 0} aria-labelledby="kpi-title">
            {data.kpis.map((k) => (
              <KpiTile key={k.id} kpi={k} locale={locale} ns={ns} label={practiceLabel(k.id)} entered={!!mine && (mine.waiting > 0 || data.waitingClosed === true)} />
            ))}
          </ul>
        </section>
      ) : null}

      {data?.cash === 'broken' ? <BrokenPart /> : data?.cash ? <CashCard cash={data.cash} locale={locale} ns={ns} /> : null}

      {mine && data && data.kpis.length > 0 ? <GoTo to={GO} /> : null}

      {data && (data.kpis.length > 0 || data.activity.length > 0) ? (
        <div className={styles.columns}>
          {data.kpis.length > 0 && !data.waitingClosed ? (
            <Card as="section" aria-labelledby="approvals-title" className={styles.panel}>
              <div className={styles.panelHead}>
                <h2 id="approvals-title" className={styles.sectionTitle}>
                  {mine ? tp('approvals.title') : t('approvals.title')}
                </h2>
                <p className={styles.caption}>{mine ? `${tp('approvals.intro')}${mine.vat && data.approvals.length > 0 ? ` ${tp('approvals.vat')}` : ''}` : t.rich('approvals.intro', { brand })}</p>
              </div>
              {data.approvals.length === 0 ? (
                <p className={styles.body}>{waitingCount > 0 ? t('approvals.unlisted', { count: waitingCount, n: formatNumber(locale, waitingCount, ns) }) : t('approvals.empty')}</p>
              ) : (
                <ul role="list" className={styles.rows}>
                  {(mine ? data.approvals.slice(0, FIRST) : data.approvals).map((a) => {
                    const title = t(`approvals.kind.${t.has(`approvals.kind.${a.kind}`) ? a.kind : 'other'}`, { ref: keep(a.ref) });
                    return (
                      <li key={a.id} className={styles.row}>
                        <div className={styles.rowMain}>
                          <span className={styles.rowTitle}>{title}</span>
                          <span className={styles.rowMeta}>
                            {a.party[locale]} · {a.reason[locale]}
                          </span>
                          {mine ? null : <StatusMark status="drafted" size={16} className={styles.rowStatus} />}
                        </div>
                        <Amount value={a.amount} locale={locale} ns={ns} className={styles.rowAmount} />
                        {demo ? null : (
                          <Link href="/chat/" className={cx(button.root, button.secondary, button.sm, styles.review)} aria-label={t('approvals.reviewLabel', { item: title })}>
                            {t('approvals.review')}
                          </Link>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
              {mine && data.approvals.length > 0 ? (
                <Link href="/approvals/" className={styles.textLink}>
                  {tp('approvals.all', { count: formatNumber(locale, waitingCount, ns) })}
                </Link>
              ) : null}
            </Card>
          ) : null}
          <div className={styles.side}>
            {live && data.today ? <Today facts={data.today} locale={locale} ns={ns} /> : null}
            {data.activity.length > 0 ? <ActivityList items={data.activity} asOf={data.asOf} locale={locale} ns={ns} /> : null}
          </div>
        </div>
      ) : loading ? (
        <><span hidden data-page-state="loading" /><LoadingMark label={t('loading')} /></>
      ) : null}
    </section>
  );
}

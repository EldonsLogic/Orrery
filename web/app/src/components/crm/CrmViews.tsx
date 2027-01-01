'use client';

// WEB-031: CRM screens on fixtures. Read only: stage moves, won and lost are not written from here
// (contracts/blueprint-modules.md, module `crm`). `allowed` is the host's check, never decided here.
import type { ReactNode } from 'react';
import Link from 'next/link';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Badge, Card, Table } from '../../ui';
import { useOpens } from '../shell/SessionProvider';
import { dayText, figureText } from '../../reports/format';
import type { FieldSet } from '../../records/access';
import {
  crm, currency, inStage, openStages, sampleFor, totalsOf,
  type Activity, type Labels, type Lead, type Opportunity,
} from './fixture';
import styles from './Crm.module.css';

type Section = 'pipeline' | 'leads';

function useText() {
  const locale = useLocale() as 'ar' | 'en';
  return {
    t: useTranslations('crm'),
    locale,
    label: (list: ReadonlyArray<{ id: string; labels: Labels }>, id: string) => list.find((x) => x.id === id)?.labels[locale] ?? id,
  };
}

/** Tenant data is isolated so it never reorders the text around it. */
const Data = ({ children }: { children: ReactNode }) => <bdi>{children}</bdi>;

function Money({ value }: { value: string }) {
  const { locale } = useText();
  return (
    <bdi dir="ltr" className={styles.money}>
      <span className={styles.currency}>{currency}</span> {figureText(value, locale, 'latn')}
    </bdi>
  );
}

/** Denied and not-found keep a page heading; it never names a record. */
function Blocked({ title, message }: { title: ReactNode; message: 'denied' | 'notFound' }) {
  const { t } = useText();
  return (
    <div className={styles.screen}>
      <header className={styles.screenHead}>
        <h1 className={styles.screenTitle}>{title}</h1>
      </header>
      <Alert tone="warning"><span hidden data-page-state={message === 'notFound' ? 'not-found' : 'error'} />{t(message)}</Alert>
    </div>
  );
}

function Frame({ allowed, section, title, subtitle, children }: { allowed: boolean; section: Section; title: ReactNode; subtitle: string; children: ReactNode }) {
  const { t } = useText();
  const opens = useOpens();
  if (!allowed) return <Blocked title={title} message="denied" />;
  return (
    <div className={styles.screen}>
      <nav aria-label={t('nav.label')} className={styles.tabs}>
        {([['pipeline', '/crm/'], ['leads', '/crm/leads/']] as const).filter(([, href]) => opens(href)).map(([id, href]) => (
          <Link key={id} href={href} className={styles.tab} aria-current={id === section ? 'page' : undefined}>
            {t(`nav.${id}`)}
          </Link>
        ))}
      </nav>
      <header className={styles.screenHead}>
        <h1 className={styles.screenTitle}>{title}</h1>
        <p className={styles.muted}>{subtitle}</p>
      </header>
      {children}
    </div>
  );
}

export function Pipeline({ allowed, rows }: { allowed: boolean; rows: readonly Opportunity[] }) {
  const { t, locale, label } = useText();
  const totals = totalsOf(rows);
  const closed = rows.filter((o) => !openStages.some((s) => s.id === o.stageId));
  const kindOf = (o: Opportunity) => crm.stages.find((s) => s.id === o.stageId)?.kind;
  return (
    <Frame allowed={allowed} section="pipeline" title={t('pipeline.title')} subtitle={t('sampleNotice')}>
      {rows.length === 0 ? (
        <Card><p className={styles.muted}>{t('pipeline.empty')}</p></Card>
      ) : (
        <>
          <dl className={styles.tiles}>
            {([['value', totals.value], ['weighted', totals.weighted]] as const).map(([key, value]) => (
              <Card key={key} className={styles.tile}>
                <dt className={styles.muted}>{t(`pipeline.${key}`)}</dt>
                <dd className={styles.figure}><Money value={value} /></dd>
              </Card>
            ))}
          </dl>
          <div className={styles.board}>
            {openStages.map((s) => (
              <section key={s.id} className={styles.column} data-stage={s.id} aria-labelledby={`stage-${s.id}`}>
                <div className={styles.columnHead}>
                  <h2 id={`stage-${s.id}`} className={styles.heading}><Data>{s.labels[locale]}</Data></h2>
                  <span className={styles.muted}>{t('probability', { percent: s.probabilityPercent })}</span>
                  <Money value={totals.stages[s.id]!} />
                </div>
                {inStage(s.id, rows).length === 0 ? (
                  <p className={styles.muted}>{t('pipeline.emptyStage')}</p>
                ) : (
                  <ul className={styles.cards}>
                    {inStage(s.id, rows).map((o) => (
                      <li key={o.id}>
                        <Link href={`/crm/opportunities/${o.id}/`} className={styles.card}>
                          <span className={styles.cardTitle}><Data>{o.title}</Data></span>
                          <span className={styles.muted}><Data>{o.customer}</Data></span>
                          <Money value={o.value} />
                          {o.state ? <Badge>{t(`state.${o.state}`)}</Badge> : null}
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            ))}
          </div>
          {closed.length > 0 && (
            <Table
              className={styles.fit}
              caption={t('outcomes.title')}
              columns={[
                { key: 'title', header: t('fields.opportunity'), rowHeader: true, wrap: true, render: (o: Opportunity) => (
                  <>
                    <Link href={`/crm/opportunities/${o.id}/`} className={styles.link}><Data>{o.title}</Data></Link>
                    <span className={`${styles.muted} ${styles.phoneOnly}`}><Data>{o.customer}</Data></span>
                  </>
                ) },
                { key: 'customer', header: t('fields.customer'), wrap: true, className: styles.secondary, render: (o: Opportunity) => <Data>{o.customer}</Data> },
                { key: 'outcome', header: t('fields.outcome'), render: (o: Opportunity) => <Badge tone={kindOf(o) === 'won' ? 'success' : 'danger'}><Data>{label(crm.stages, o.stageId)}</Data></Badge> },
                { key: 'reason', header: t('fields.lostReason'), className: styles.secondary, render: (o: Opportunity) => (o.lostReasonId ? <Data>{label(crm.lostReasons, o.lostReasonId)}</Data> : null) },
                { key: 'value', header: t('fields.value'), numeric: true, render: (o: Opportunity) => <Money value={o.value} /> },
              ]}
              rows={closed}
              rowKey={(o) => o.id}
            />
          )}
        </>
      )}
    </Frame>
  );
}

export function LeadList({ allowed, rows }: { allowed: boolean; rows: readonly Lead[] }) {
  const { t, label } = useText();
  return (
    <Frame allowed={allowed} section="leads" title={t('leads.title')} subtitle={t('sampleNotice')}>
      <Table
        className={styles.fit}
        caption={t('leads.title')}
        captionHidden
        columns={[
          { key: 'name', header: t('fields.name'), rowHeader: true, wrap: true, render: (l: Lead) => <Link href={`/crm/leads/${l.id}/`} className={styles.link}><Data>{l.name}</Data></Link> },
          { key: 'source', header: t('fields.source'), render: (l: Lead) => <Data>{label(crm.leadSources, l.sourceId)}</Data> },
          { key: 'campaign', header: t('fields.campaign'), render: (l: Lead) => (l.campaign ? <Data>{l.campaign}</Data> : <span className={styles.muted}>{t('none')}</span>) },
        ]}
        rows={rows}
        rowKey={(l) => l.id}
        empty={t('leads.empty')}
      />
    </Frame>
  );
}

/** Fields hidden for the caller's role are left out, label and value, as on the record screens. */
function Fields({ items, hidden }: { items: ReadonlyArray<readonly [string, ReactNode]>; hidden: FieldSet }) {
  const { t } = useText();
  return (
    <Card as="section">
      <dl className={styles.fields}>
        {items.filter(([key]) => !hidden.has(key)).map(([key, value]) => (
          <div key={key} className={styles.field}>
            <dt className={styles.muted}>{t(`fields.${key}`)}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}

function Activities({ items }: { items: readonly Activity[] }) {
  const { t, locale } = useText();
  return (
    <Card as="section" aria-labelledby="crm-activities">
      <h2 id="crm-activities" className={styles.heading}>{t('activities.title')}</h2>
      {items.length === 0 ? (
        <p className={styles.muted}>{t('activities.empty')}</p>
      ) : (
        <ul className={styles.activities}>
          {items.map((a) => (
            <li key={a.id} className={styles.activity}>
              <Badge>{t(`activities.type.${a.type}`)}</Badge>
              <span className={styles.subject}><Data>{a.subject}</Data></span>
              <time dateTime={a.due} className={styles.muted}>{dayText(a.due, locale)}</time>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

const phone = (mobile: string) => <bdi dir="ltr">{mobile}</bdi>;

export function LeadRecord({ allowed, hidden, id }: { allowed: boolean; hidden: FieldSet; id: string }) {
  const { t, locale, label } = useText();
  const lead = sampleFor(locale).leads.find((l) => l.id === id);
  if (!allowed || !lead) return <Blocked title={t('leads.record')} message={allowed ? 'notFound' : 'denied'} />;
  return (
    <Frame allowed section="leads" title={<Data>{lead.name}</Data>} subtitle={t('leads.record')}>
      <Fields
        hidden={hidden}
        items={[
          ['mobile', phone(lead.mobile)],
          ['source', <Data key="s">{label(crm.leadSources, lead.sourceId)}</Data>],
          ['campaign', lead.campaign ? <Data>{lead.campaign}</Data> : t('none')],
        ]}
      />
      <Activities items={lead.activities} />
    </Frame>
  );
}

export function OpportunityRecord({ allowed, hidden, id }: { allowed: boolean; hidden: FieldSet; id: string }) {
  const { t, locale, label } = useText();
  const o = sampleFor(locale).opportunities.find((x) => x.id === id);
  if (!allowed || !o) return <Blocked title={t('pipeline.record')} message={allowed ? 'notFound' : 'denied'} />;
  const stage = crm.stages.find((s) => s.id === o.stageId);
  const items: Array<readonly [string, ReactNode]> = [
    ['customer', <Data key="c">{o.customer}</Data>],
    ['contact', <Data key="p">{o.contact}</Data>],
    ['mobile', phone(o.mobile)],
    ['value', <Money key="v" value={o.value} />],
    ['stage', <Data key="s">{label(crm.stages, o.stageId)}</Data>],
    ['probability', t('percent', { percent: stage?.probabilityPercent ?? 0 })],
    ['campaign', o.campaign ? <Data>{o.campaign}</Data> : t('none')],
  ];
  if (o.state) items.push(['recordState', <Badge key="r">{t(`state.${o.state}`)}</Badge>]);
  if (o.lostReasonId) items.push(['lostReason', <Data key="l">{label(crm.lostReasons, o.lostReasonId)}</Data>]);
  return (
    <Frame allowed section="pipeline" title={<Data>{o.title}</Data>} subtitle={t('pipeline.record')}>
      <Fields items={items} hidden={hidden} />
      <Activities items={o.activities} />
    </Frame>
  );
}

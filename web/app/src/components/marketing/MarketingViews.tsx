'use client';

// WEB-034: marketing screens on fixtures. Read only: nothing here creates, sends, schedules or approves, and consent
// is never written (contracts/blueprint-modules.md, module `marketing`). `allowed` is the host's check.
import type { ReactNode } from 'react';
import Link from 'next/link';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Badge, Card, Table } from '../../ui';
import { useOpens } from '../shell/SessionProvider';
import { StatusBadge } from '../records/StatusBadge';
import { dayText } from '../../reports/format';
import {
  consentState, coversMarketing, fieldLabels, marketing, sampleFor,
  type Campaign, type ConsentRecord, type Segment,
} from './fixture';
// The same page, tab and field styles as the CRM screens.
import styles from '../crm/Crm.module.css';
import own from './Marketing.module.css';

type Section = 'campaigns' | 'segments' | 'consent' | 'email';
const sections = [['campaigns', '/marketing/'], ['segments', '/marketing/segments/'], ['consent', '/marketing/consent/'], ['email', '/marketing/email/']] as const;

function useText() {
  const locale = useLocale() as 'ar' | 'en';
  const t = useTranslations('marketing');
  /** The name of a template or a value of our sample; anything else reads as it is stored. */
  const named = (stored: string) => (t.has(`sample.${stored}`) ? t(`sample.${stored}`) : stored);
  return { t, locale, named };
}

/** Tenant data is isolated so it never reorders the text around it. */
const Data = ({ children }: { children: ReactNode }) => <bdi>{children}</bdi>;

/** Denied and not-found keep a page heading; it never names a record. */
function Blocked({ title, message }: { title: string; message: 'denied' | 'notFound' }) {
  const { t } = useText();
  return (
    <div className={styles.page}>
      <h1 className={styles.title}>{title}</h1>
      <Alert tone="warning"><span hidden data-page-state={message === 'notFound' ? 'not-found' : 'error'} />{t(message)}</Alert>
    </div>
  );
}

/** A record page sits inside its section, so its tab is marked 'true' and the current page is left unclaimed. */
export function SectionTabs({ current, record }: { current: Section; record?: boolean }) {
  const { t } = useText();
  const opens = useOpens();
  return (
    <nav aria-label={t('nav.label')} className={`${styles.tabs} ${own.sections}`}>
      {sections.filter(([, href]) => opens(href)).map(([id, href]) => (
        <Link key={id} href={href} className={styles.tab} aria-current={id === current ? (record ? 'true' : 'page') : undefined}>
          {t(`nav.${id}`)}
        </Link>
      ))}
    </nav>
  );
}

function Frame({ section, title, subtitle, record, children }: { section: Section; title: ReactNode; subtitle: string; record?: boolean; children: ReactNode }) {
  return (
    <div className={styles.page}>
      <SectionTabs current={section} record={record} />
      <header className={styles.head}>
        <h1 className={styles.title}>{title}</h1>
        <p className={styles.muted}>{subtitle}</p>
      </header>
      {children}
    </div>
  );
}

function Channels({ campaign }: { campaign: Campaign }) {
  const { t } = useText();
  const on = (['messaging', 'email'] as const).filter((c) => campaign[c]);
  if (on.length === 0) return <span className={styles.muted}>{t('campaigns.noChannel')}</span>;
  return <span className={own.marks}>{on.map((c) => <Badge key={c}>{t(`channelKind.${c}`)}</Badge>)}</span>;
}

export function CampaignList({ allowed, rows }: { allowed: boolean; rows: readonly Campaign[] }) {
  const { t } = useText();
  if (!allowed) return <Blocked title={t('campaigns.title')} message="denied" />;
  return (
    <Frame section="campaigns" title={t('campaigns.title')} subtitle={t('sampleNotice')}>
      <Alert tone="info">{t('campaigns.approvalNotice')}</Alert>
      <Table
        className={styles.fit}
        caption={t('campaigns.title')}
        captionHidden
        columns={[
          { key: 'name', header: t('fields.campaign'), rowHeader: true, wrap: true, render: (c: Campaign) => <Link href={`/marketing/campaigns/${c.id}/`} className={styles.link}><Data>{c.name}</Data></Link> },
          { key: 'channels', header: t('fields.channels'), wrap: true, render: (c: Campaign) => <Channels campaign={c} /> },
          { key: 'status', header: t('fields.status'), render: () => <Badge>{t('draft')}</Badge> },
        ]}
        rows={rows}
        rowKey={(c) => c.id}
        empty={t('campaigns.empty')}
      />
    </Frame>
  );
}

function Section({ id, title, items }: { id: string; title: string; items: ReadonlyArray<readonly [string, ReactNode]> }) {
  const { t } = useText();
  return (
    <Card as="section" aria-labelledby={id}>
      <h2 id={id} className={styles.heading}>{title}</h2>
      <dl className={own.facts}>
        {items.map(([key, value]) => (
          <div key={key} className={styles.field}>
            <dt className={styles.muted}>{t(`fields.${key}`)}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}

export function CampaignRecord({ allowed, id }: { allowed: boolean; id: string }) {
  const { t, locale, named } = useText();
  const campaign = sampleFor(locale).campaigns.find((c) => c.id === id);
  if (!allowed || !campaign) return <Blocked title={t('campaigns.record')} message={allowed ? 'notFound' : 'denied'} />;
  const { messaging, email } = campaign;
  const template = marketing.emailTemplates.find((x) => x.id === email?.templateId);
  const onOff = (on: boolean) => t(on ? 'on' : 'off');
  return (
    <Frame section="campaigns" title={<Data>{campaign.name}</Data>} subtitle={t('campaigns.record')} record>
      <Alert tone="info">{t('campaigns.approvalNotice')}</Alert>
      {!messaging && !email ? <Card><p className={styles.muted}>{t('campaigns.noMessages')}</p></Card> : null}
      {messaging ? (
        <Section
          id="marketing-messaging"
          title={t('messaging.title')}
          items={[
            ['template', <Data key="t">{named(messaging.templateName)}</Data>],
            ['status', <Badge key="s">{t('draft')}</Badge>],
          ]}
        />
      ) : null}
      {email ? (
        <Section
          id="marketing-email"
          title={t('email.title')}
          items={[
            ['template', <Data key="t">{template?.labels[locale] ?? email.templateId}</Data>],
            ['status', <Badge key="s">{t('draft')}</Badge>],
            ['clickTracking', onOff(marketing.tracking.clicks)],
            ['openTracking', onOff(marketing.tracking.opens)],
          ]}
        />
      ) : null}
    </Frame>
  );
}

/** One whole message per operator, so each language orders its own sentence. */
function Rule({ segment, filter }: { segment: Segment; filter: Segment['filters'][number] }) {
  const { t, locale, named } = useText();
  const words = (v: string | number | boolean) => (typeof v === 'boolean' ? t(v ? 'yes' : 'no') : named(String(v)));
  const values = (Array.isArray(filter.value) ? filter.value : [filter.value ?? '']).map(words);
  // Each value is isolated on its own, so mixed scripts in a list never reorder each other.
  const list = new Intl.ListFormat(locale, { type: 'disjunction' }).formatToParts(values);
  return (
    <li className={styles.activity}>
      <span>
        {t.rich(`op.${filter.op}`, {
          field: fieldLabels[`${segment.audience}.${filter.field}`]?.[locale] ?? filter.field,
          value: '',
          d: (chunks) => <Data>{chunks}</Data>,
          v: () => <>{list.map((p, i) => (p.type === 'element' ? <Data key={i}>{p.value}</Data> : p.value))}</>,
        })}
      </span>
    </li>
  );
}

/** `rows` are already limited to the segments the caller may see. No member counts: they must be counted within the viewer's row scope (BPL-060). */
export function SegmentList({ allowed, rows }: { allowed: boolean; rows: readonly Segment[] }) {
  const { t, locale } = useText();
  if (!allowed) return <Blocked title={t('segments.title')} message="denied" />;
  return (
    <Frame section="segments" title={t('segments.title')} subtitle={t('sampleNotice')}>
      <p className={styles.muted}>{t('segments.about')}</p>
      {rows.length === 0 ? (
        <Card><p className={styles.muted}>{t('segments.empty')}</p></Card>
      ) : (
        rows.map((s) => (
          <Card key={s.id} as="section" aria-labelledby={`segment-${s.id}`}>
            <h2 id={`segment-${s.id}`} className={styles.heading}><Data>{s.labels[locale]}</Data></h2>
            <p className={styles.muted}>{t(`audience.${s.audience}`)}</p>
            <ul className={styles.activities}>
              {s.filters.map((f, i) => <Rule key={i} segment={s} filter={f} />)}
            </ul>
          </Card>
        ))
      )}
    </Frame>
  );
}

export function Consent({ allowed, records }: { allowed: boolean; records: readonly ConsentRecord[] }) {
  const { t, locale } = useText();
  if (!allowed) return <Blocked title={t('consent.title')} message="denied" />;
  const { current, earlier } = consentState(records);
  const { contactNames } = sampleFor(locale);
  const countries = new Intl.DisplayNames([locale], { type: 'region' });
  const two = (first: ReactNode, second: string) => (
    <>
      {first}
      <span className={`${styles.muted} ${own.second}`}>{second}</span>
    </>
  );
  const columns = [
    { key: 'contact', header: t('fields.contact'), rowHeader: true, wrap: true, render: (r: ConsentRecord) => <Data>{contactNames[r.contactRef] ?? r.contactRef}</Data> },
    { key: 'channel', header: t('fields.channel'), wrap: true, render: (r: ConsentRecord) => two(<Data>{t(`channel.${r.channel}`)}</Data>, countries.of(r.country) ?? r.country) },
    { key: 'purpose', header: t('fields.purpose'), wrap: true, render: (r: ConsentRecord) => t(`purpose.${r.purpose}`) },
  ];
  const state = (render: (r: ConsentRecord) => ReactNode) => ({ key: 'state', header: t('fields.consent'), wrap: true, render });
  // The day is cut from the UTC instant until the live screen has the tenant's timezone.
  const recorded = {
    key: 'recorded', header: t('fields.recorded'), wrap: true,
    render: (r: ConsentRecord) => two(<time dateTime={r.recordedAt}>{dayText(r.recordedAt.slice(0, 10), locale)}</time>, t(`by.${r.capturedBy}`)),
  };
  return (
    <Frame section="consent" title={t('consent.title')} subtitle={t('sampleNotice')}>
      <Alert tone="info">{t('consent.rules')}</Alert>
      <Table
        caption={t('consent.current')}
        columns={[
          ...columns,
          state((r) => <StatusBadge tone={r.state === 'granted' ? 'success' : 'danger'} label={t(`state.${r.state}`)} />),
          { key: 'marketing', header: t('fields.canReceive'), render: (r: ConsentRecord) => t(coversMarketing(r) ? 'yes' : 'no') },
          recorded,
        ]}
        rows={current}
        rowKey={(r) => r.consentId}
        empty={t('consent.empty')}
      />
      {/* A replaced record says so in its own cell, with no colour: the caption can scroll out of view on a phone. */}
      {earlier.length > 0 && <Table caption={t('consent.earlier')} columns={[...columns, state((r) => <Badge>{t(`replaced.${r.state}`)}</Badge>), recorded]} rows={earlier} rowKey={(r) => r.consentId} />}
    </Frame>
  );
}

'use client';

// WEB-035: omnichannel inbox on fixtures. Read only: nothing here replies, sends or confirms. Customer text is
// untrusted (contracts/connector-messaging.md section 2): plain text only, never markup, never a link.
import Link from 'next/link';
import { useState } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { onlineDemo } from '../../lib/live';
import { Alert, Badge, Select, TextField } from '../../ui';
import { byTime, deliveryOf, filterConversations, sampleFor, threadOf, timeOf, type Channel, type Conversation, type Message } from './fixture';
// The same page and card styles as the CRM screens.
import styles from '../crm/Crm.module.css';
import own from './Inbox.module.css';

/** Folds case, Arabic marks (NFKD also splits hamza and madda off the alef), tatweel and the yeh, teh marbuta and kaf variants so a typed name finds the stored one. */
const fold = (text: string): string =>
  text
    .normalize('NFKD')
    .replace(/[\u0300-\u036f\u064b-\u065f\u0670\u0640]/g, '')
    .replace(/[\u0649\u06cc]/g, '\u064a')
    .replace(/\u0629/g, '\u0647')
    .replace(/\u06a9/g, '\u0643')
    .toLowerCase()
    .replace(/\s+/g, ' ')
    .trim();
/** Names only, never message text. */
export const nameMatches = (query: string, name: string): boolean => fold(name).includes(fold(query));

// One formatter per locale: every bubble asks for it on every render.
const formats = new Map<string, Intl.DateTimeFormat>();
function formatFor(locale: string) {
  let format = formats.get(locale);
  if (!format) {
    format = new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit', timeZone: 'UTC', timeZoneName: 'short' });
    formats.set(locale, format);
  }
  return format;
}

function useText() {
  const t = useTranslations('inbox');
  const locale = useLocale();
  const format = formatFor(locale);
  const { contactNames, conversations, messages } = sampleFor(locale);
  return {
    t,
    conversations,
    thread: (c: Conversation) => threadOf(c.conversationId, messages),
    when: (iso: string) => <time dateTime={iso}>{format.format(new Date(iso))}</time>,
    whenText: (iso: string) => format.format(new Date(iso)),
    // An internal contact reference is never shown as a name.
    nameOf: (c: Conversation) => contactNames[c.contactRef] ?? t('unknownContact'),
  };
}

const STATE_TONE = { open: 'success', closed: 'neutral', blocked: 'danger' } as const;

/** Denied and not-found keep a page heading; it never names a contact. */
function Blocked({ message, list }: { message: 'denied' | 'notFound'; list?: boolean }) {
  const { t } = useText();
  const title = <h1 className={list ? own.heading : styles.title}>{t('title')}</h1>;
  return (
    <div className={list ? own.page : styles.page}>
      {list ? <header className={own.header}>{title}</header> : title}
      <Alert tone="warning"><span hidden data-page-state={message === 'notFound' ? 'not-found' : 'error'} />{t(message)}</Alert>
    </div>
  );
}

/** The text key for a message without words to show. A kind the screen does not know reads as unsupported. */
const standIn = (type: string) => (type === 'withdrawn' ? 'withdrawn' : 'unsupported');

/** One line for the list: the customer's or our words, or what stands in for them. */
export function Preview({ message }: { message: Message }) {
  const { t } = useText();
  if (message.kind === 'inbound_message') return message.content.type === 'text' ? <bdi>{message.content.text}</bdi> : <>{t(standIn(message.content.type))}</>;
  return message.text ? <bdi>{message.text}</bdi> : <>{t('templateSent')}</>;
}

type Filter = { channel: Channel | 'all'; state: Conversation['state'] | 'all'; query?: string };
const CHANNELS: readonly Channel[] = ['whatsapp', 'instagram', 'messenger', 'sms'];
const STATES: readonly Conversation['state'][] = ['open', 'closed', 'blocked'];

export function ConversationList({ allowed, rows, initial }: { allowed: boolean; rows: readonly Conversation[]; initial?: Filter }) {
  const { t, when, nameOf, thread } = useText();
  const [filter, setFilter] = useState<Filter>(initial ?? { channel: 'all', state: 'all', query: '' });
  if (!allowed) return <Blocked message="denied" list />;
  const latest = (c: Conversation) => thread(c).at(-1);
  const sorted = filterConversations(rows, filter.channel, filter.state).filter((c) => nameMatches(filter.query ?? '', nameOf(c))).sort((a, b) => byTime(latest(b), latest(a)));
  return (
    <div className={own.page}>
      <header className={own.header}>
        <h1 className={own.heading}>{t('title')}</h1>
        <p className={styles.muted}>{t('sampleNotice')}</p>
        {onlineDemo() ? <p className={styles.muted}>{t('demoChannels')}</p> : null}
      </header>
      <div className={own.filters}>
        <TextField className={own.search} type="search" autoComplete="off" label={t('filter.search')} value={filter.query ?? ''} onChange={(e) => setFilter({ ...filter, query: e.target.value })} />
        <Select label={t('filter.channel')} value={filter.channel} onChange={(e) => setFilter({ ...filter, channel: e.target.value as Filter['channel'] })}>
          <option value="all">{t('filter.all')}</option>
          {CHANNELS.map((c) => <option key={c} value={c}>{t(`channel.${c}`)}</option>)}
        </Select>
        <Select label={t('filter.state')} value={filter.state} onChange={(e) => setFilter({ ...filter, state: e.target.value as Filter['state'] })}>
          <option value="all">{t('filter.all')}</option>
          {STATES.map((s) => <option key={s} value={s}>{t(`state.${s}`)}</option>)}
        </Select>
      </div>
      <div className={own.results}>
        <p className={styles.muted} role="status">
          {rows.length === 0 ? t('empty') : sorted.length === 0 ? t('noMatch') : t('results', { count: sorted.length })}
        </p>
        {sorted.length === 0 ? null : (
          <ul className={own.list}>
            {sorted.map((c) => {
              const last = latest(c);
              return (
                <li key={c.conversationId}>
                  <Link href={`/inbox/${c.conversationId}/`} className={own.row}>
                    <span className={own.top}>
                      <span className={styles.cardTitle}><bdi>{nameOf(c)}</bdi></span>
                      {last ? <span className={own.time}>{when(timeOf(last))}</span> : null}
                    </span>
                    {last ? <span className={own.preview}><Preview message={last} /></span> : null}
                    <span className={own.badges}>
                      <Badge>{t(`channel.${c.channel}`)}</Badge>
                      <Badge tone={STATE_TONE[c.state]}>{t(`state.${c.state}`)}</Badge>
                    </span>
                  </Link>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </div>
  );
}

export function Bubble({ message, name }: { message: Message; name: string }) {
  const { t, when } = useText();
  /** The name of a template of our sample; anything else reads as it is stored. */
  const templateName = (stored: string) => (t.has(`sample.${stored}`) ? t(`sample.${stored}`) : stored);
  const inbound = message.kind === 'inbound_message';
  const delivery = inbound ? undefined : deliveryOf(message.messageId);
  return (
    <li className={`${own.bubble} ${inbound ? own.in : own.out}`}>
      <p className={styles.muted}>{inbound ? <bdi>{name}</bdi> : t(`origin.${message.origin}`)}</p>
      {message.kind === 'inbound_message' ? (
        message.content.type === 'text' ? (
          <p className={own.text} dir="auto">{message.content.text}</p>
        ) : (
          <p className={styles.muted}>{t(standIn(message.content.type))}</p>
        )
      ) : message.text ? (
        <p className={own.text} dir="auto">{message.text}</p>
      ) : (
        <p className={own.text}>
          {t.rich('template', { name: templateName(message.templateId ?? ''), d: (chunks) => <bdi>{chunks}</bdi> })}
        </p>
      )}
      <p className={`${styles.muted} ${own.badges}`}>
        {when(timeOf(message))}
        {message.kind === 'inbound_message' ? message.content.flags.map((f) => <Badge key={f} tone="warning">{t(`flag.${f}`)}</Badge>) : null}
        {delivery ? <Badge tone={delivery === 'failed' || delivery === 'expired' ? 'danger' : 'neutral'}>{t(`delivery.${delivery}`)}</Badge> : null}
      </p>
    </li>
  );
}

export function Thread({ allowed, id, now }: { allowed: boolean; id: string; now?: number }) {
  const { t, whenText, nameOf, conversations, thread } = useText();
  const [openedAt] = useState(() => Date.now());
  const c = conversations.find((x) => x.conversationId === id);
  if (!allowed || !c) return <Blocked message={allowed ? 'notFound' : 'denied'} />;
  // The device clock only withdraws the offer once the stored time has passed. Whether a send is allowed is
  // decided by the server, never here.
  const windowAhead = c.windowOpenUntil !== null && Date.parse(c.windowOpenUntil) > (now ?? openedAt);
  const instagram = c.channel === 'instagram'; // it has no templates: outside the window only the customer can reopen it
  const reply =
    c.state === 'blocked' ? t('reply.blocked')
    : c.channel === 'sms' ? t('reply.sms')
    : c.state === 'open' && c.windowOpenUntil && windowAhead ? t(instagram ? 'reply.instagramWindow' : 'reply.window', { time: whenText(c.windowOpenUntil) })
    : t(instagram ? 'reply.instagramNoWindow' : 'reply.noWindow');
  return (
    <div className={styles.page}>
      <Link href="/inbox/" className={`${styles.link} ${own.back}`}>{t('back')}</Link>
      <header className={styles.head}>
        <h1 className={styles.title}><bdi>{nameOf(c)}</bdi></h1>
        <p className={own.badges}>
          <Badge>{t(`channel.${c.channel}`)}</Badge>
          <Badge tone={STATE_TONE[c.state]}>{t(`state.${c.state}`)}</Badge>
        </p>
        <p className={styles.muted}>{reply}</p>
      </header>
      <Alert tone="info">{t('untrusted')}</Alert>
      <ol className={own.thread} aria-label={t('messages')}>
        {thread(c).map((m) => <Bubble key={m.messageId} message={m} name={nameOf(c)} />)}
      </ol>
    </div>
  );
}

import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import type { ReactElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import { describe, expect, it } from 'vitest';
import ar from '../../../messages/ar.json';
import en from '../../../messages/en.json';
import conversation from '../../../../../contracts/examples/connector-messaging-conversation-open.json';
import inbound from '../../../../../contracts/examples/connector-messaging-inbound-text.json';
import unsupported from '../../../../../contracts/examples/connector-messaging-inbound-unsupported.json';
import draft from '../../../../../contracts/examples/connector-messaging-send-agent-draft-reply.json';
import delivered from '../../../../../contracts/examples/connector-messaging-status-delivered.json';
import failed from '../../../../../contracts/examples/connector-messaging-status-failed.json';
import { byTime, conversations, filterConversations, deliveryOf, maySee, messages, sampleFor, threadOf, timeOf, type Message } from './fixture';
import { ConversationList, Thread, nameMatches } from './InboxViews';

const render = (locale: 'ar' | 'en', el: ReactElement) =>
  renderToStaticMarkup(
    <NextIntlClientProvider locale={locale} messages={{ inbox: locale === 'ar' ? ar.inbox : en.inbox }} timeZone="UTC" onError={(e) => { throw e; }}>
      {el}
    </NextIntlClientProvider>,
  );

describe('inbox fixture follows the DSC-022 contract', () => {
  const thread = threadOf(conversation.conversationId);
  it('mirrors the example conversation, messages and statuses', () => {
    const { conversationId, channel, contactRef, state, windowOpenUntil } = conversation;
    expect(conversations[0]).toEqual({ conversationId, channel, contactRef, state, windowOpenUntil });
    for (const e of [inbound, unsupported]) {
      const m = thread.find((x) => x.messageId === e.messageId);
      expect(m).toMatchObject({ kind: e.kind, providerSentAt: e.providerSentAt, content: { type: e.content.type, flags: e.content.flags } });
    }
    expect(thread.find((x) => x.kind === 'send_request' && x.origin === 'agent_draft')).toMatchObject({ text: draft.text });
    expect(deliveryOf(delivered.messageId)).toBe(delivered.status);
    expect(deliveryOf(failed.messageId)).toBe(failed.status);
  });
  it('carries only channels the contract allows traffic on, and no SMS window', () => {
    for (const c of conversations) {
      expect(['whatsapp', 'messenger', 'sms']).toContain(c.channel);
      if (c.channel === 'sms') expect(c.windowOpenUntil).toBeNull();
    }
    for (const m of messages) expect(conversations.some((c) => c.conversationId === m.conversationId)).toBe(true);
  });
  it('never steps a delivery status back', () => {
    const of = (...s: Array<'sent' | 'delivered' | 'read' | 'failed'>) => deliveryOf('m', s.map((status) => ({ messageId: 'm', status })));
    expect(of('delivered', 'sent')).toBe('delivered');
    expect(of('read', 'delivered')).toBe('read');
    expect(of('sent', 'failed')).toBe('failed');
    expect(of('delivered', 'failed')).toBe('delivered');
    expect(of()).toBeUndefined();
  });
  it('orders times as instants, not as text', () => {
    const at = (messageId: string, sentAt: string): Message => ({ kind: 'send_request', messageId, conversationId: 'c', sentAt, origin: 'human' });
    // As text both pairs sort the wrong way round.
    const whole = at('whole', '2026-01-01T09:00:00Z');
    const fraction = at('fraction', '2026-01-01T09:00:00.500Z');
    const offset = at('offset', '2026-01-01T11:00:00+03:00');
    expect(threadOf('c', [fraction, whole, offset]).map((m) => m.messageId)).toEqual(['offset', 'whole', 'fraction']);
    // A conversation with no message sorts as oldest.
    expect([undefined, whole, fraction].sort((a, b) => byTime(b, a))).toEqual([fraction, whole, undefined]);
  });
  it('lets only the owner in', () => {
    expect(maySee(['owner'])).toBe(true);
    expect(maySee(['sales_rep'])).toBe(false);
    expect(maySee([])).toBe(false);
  });
});

describe('inbox filter', () => {
  it('keeps rows by channel and state, and everything for "all"', () => {
    expect(filterConversations(conversations, 'all', 'all')).toEqual(conversations);
    const sms = filterConversations(conversations, 'sms', 'all');
    expect(sms.map((c) => c.conversationId)).toContain('conv_0003');
    expect(sms.every((c) => c.channel === 'sms')).toBe(true);
    const blocked = filterConversations(conversations, 'all', 'blocked');
    expect(blocked.map((c) => c.conversationId)).toEqual(['conv_0003']);
    expect(filterConversations(conversations, 'messenger', 'closed').map((c) => c.conversationId)).toEqual(['conv_0002']);
    expect(filterConversations(conversations, 'whatsapp', 'closed')).toEqual([]);
    expect(filterConversations(conversations, 'messenger', 'blocked')).toEqual([]);
  });
});

describe.each(['en', 'ar'] as const)('inbox screens (%s)', (locale) => {
  const t = (locale === 'ar' ? ar : en).inbox;
  const { contactNames, conversations } = sampleFor(locale);
  const all = (allowed: boolean) => [
    <ConversationList key="l" allowed={allowed} rows={conversations} />,
    ...conversations.map((c) => <Thread key={c.conversationId} allowed={allowed} id={c.conversationId} />),
  ];

  it('offers no control that writes or sends', () => {
    // The one input is the list's name search; it changes the view and sends nothing.
    for (const el of all(true)) expect(render(locale, el).replace(/<input\b[^>]*type="search"[^>]*>/g, '')).not.toMatch(/<(button|input|textarea|form)\b/);
    for (const c of conversations) expect(render(locale, <Thread allowed id={c.conversationId} />)).not.toMatch(/<select\b/);
  });
  it('shows no contact or message to a role without access', () => {
    for (const el of all(false)) {
      const out = render(locale, el);
      expect(out).toContain(t.denied);
      expect(out).not.toContain(contactNames.ct_0042);
      expect(out).not.toContain('SO-0012');
    }
  });
  it('lists WhatsApp, Messenger and SMS threads newest first, and says Instagram is not available', () => {
    const out = render(locale, <ConversationList allowed rows={conversations} />);
    for (const c of conversations) {
      expect(out).toMatch(new RegExp(`href="/inbox/${c.conversationId}/?"`));
      expect(out).toContain(t.channel[c.channel]);
    }
    expect(out.indexOf('conv_0001')).toBeLessThan(out.indexOf('conv_0002'));
    expect(out.indexOf('conv_0002')).toBeLessThan(out.indexOf('conv_0003'));
    expect(out).toContain(t.instagram);
    expect(render(locale, <ConversationList allowed rows={[]} />)).toContain(t.empty);
  });
  it('offers channel and state filters, and says when none match', () => {
    const out = render(locale, <ConversationList allowed rows={conversations} />);
    for (const s of [t.filter.channel, t.filter.state, t.filter.all]) expect(out).toContain(s);
    expect((out.match(/<select\b/g) ?? []).length).toBe(2);
    const none = render(locale, <ConversationList allowed rows={conversations} initial={{ channel: 'messenger', state: 'blocked' }} />);
    expect(none).toContain(t.noMatch);
    expect(none).not.toContain('href="/inbox/conv_');
    const sms = render(locale, <ConversationList allowed rows={conversations} initial={{ channel: 'sms', state: 'all' }} />);
    expect(sms).toMatch(/href="\/inbox\/conv_0003\/?"/);
    expect(sms).not.toContain('href="/inbox/conv_0001');
    expect(sms.match(/role="status"/g)).toHaveLength(1);
    expect(sms).not.toContain(t.noMatch);
    expect(none.match(/role="status"/g)).toHaveLength(1);
  });
  it('matches a typed name without case, accents, Arabic marks or letter variants', () => {
    expect(nameMatches('', 'Sample Buyer')).toBe(true);
    expect(nameMatches('  sample ', 'Sample Buyer')).toBe(true);
    expect(nameMatches('BUYER', 'Sample Buyer')).toBe(true);
    expect(nameMatches('shop', 'Sample Buyer')).toBe(false);
    expect(nameMatches('مشتر', 'مشترٍ تجريبي')).toBe(true);
    expect(nameMatches('مُشتَر', 'مشترٍ تجريبي')).toBe(true);
    expect(nameMatches('أحمد', 'احمد')).toBe(true);
  });
  it('folds each Arabic variant on its own', () => {
    expect(nameMatches('احمد', 'أحمد')).toBe(true); // alef with hamza (NFKD)
    expect(nameMatches('ايمن', 'إيمن')).toBe(true); // alef with hamza below (NFKD)
    expect(nameMatches('ادم', 'آدم')).toBe(true); // alef with madda (NFKD)
    expect(nameMatches('مصطفي', 'مصطفى')).toBe(true); // alef maksura to yeh
    expect(nameMatches('علي', 'علی')).toBe(true); // Farsi yeh to yeh
    expect(nameMatches('محمد', 'مـحـمـد')).toBe(true); // tatweel
    expect(nameMatches('فاطمه', 'فاطمة')).toBe(true); // teh marbuta to heh
    expect(nameMatches('كريم', 'کریم')).toBe(true); // Farsi kaf and yeh
    expect(nameMatches('sample  buyer', 'Sample Buyer')).toBe(true); // runs of spaces
    expect(nameMatches('sample buyer', 'Sample   Buyer')).toBe(true);
    expect(nameMatches('x', 'Unknown contact')).toBe(false);
  });
  it('offers a name search that narrows the list and says when nothing matches', () => {
    const out = render(locale, <ConversationList allowed rows={conversations} />);
    expect(out).toContain(t.filter.search);
    expect(out).toMatch(/<input\b[^>]*type="search"/);
    const hit = render(locale, <ConversationList allowed rows={conversations} initial={{ channel: 'all', state: 'all', query: contactNames.ct_0063 }} />);
    expect(hit).toMatch(/href="\/inbox\/conv_0003\/?"/);
    expect(hit).not.toContain('href="/inbox/conv_0001');
    const none = render(locale, <ConversationList allowed rows={conversations} initial={{ channel: 'all', state: 'all', query: 'zzz' }} />);
    expect(none).toContain(t.noMatch);
    expect(none).not.toContain('href="/inbox/conv_');
  });
  it('searches names only: a word found only in message text finds no thread', () => {
    for (const query of ['invoice', 'STOP', 'الفواتير', 'إيقاف', 'متوفر']) {
      const out = render(locale, <ConversationList allowed rows={conversations} initial={{ channel: 'all', state: 'all', query }} />);
      expect(out).toContain(t.noMatch);
      expect(out).not.toContain('href="/inbox/conv_');
    }
  });
  it('shows customer text as plain text, flagged, and never as a link or markup', () => {
    const out = render(locale, <Thread allowed id="conv_0002" />);
    expect(out).toContain('https://example.com/item');
    expect(out).not.toMatch(/href="https?:/);
    expect(out).toContain(t.flag.link);
    expect(out).toContain(t.untrusted);
    expect(render(locale, <Thread allowed id="conv_0001" />)).toContain(t.flag.instruction_like);
  });
  it('words unsupported content, drafts and delivery, with no internal codes', () => {
    const out = render(locale, <Thread allowed id="conv_0001" />);
    for (const s of [t.unsupported, t.origin.agent_draft, t.delivery.failed, t.delivery.delivered]) expect(out).toContain(s);
    expect(out).not.toMatch(/MSG-\d|wamid|sha256|secret:/);
  });
  it('names a contact it cannot resolve in words, never by internal id', () => {
    const out = render(locale, <ConversationList allowed rows={[{ ...conversations[0]!, contactRef: 'ct_9999' }]} />);
    expect(out).toContain(t.unknownContact);
    expect(out).not.toContain('ct_9999');
  });
  it('says what may be sent on each thread', () => {
    const allowedUntil = t.reply.window.split('{time}')[0]!;
    const until = Date.parse(conversations[0]!.windowOpenUntil!);
    const at = (hours: number) => render(locale, <Thread allowed id="conv_0001" now={until + hours * 3_600_000} />);
    const said = threadOf('conv_0001', sampleFor(locale).messages)[0]!;
    expect(render(locale, <Thread allowed id="conv_0003" />)).toContain(t.reply.blocked);
    expect(at(-23)).toContain(`<time dateTime="${timeOf(said)}">`);
    expect(at(-23)).toContain(allowedUntil);
    // Once the window time has passed, the thread must not say replies are still allowed.
    for (const hours of [0, 1500]) {
      expect(at(hours)).toContain(t.reply.noWindow);
      expect(at(hours)).not.toContain(allowedUntil);
    }
    // Without a `now` from the caller the screen reads the current time.
    expect(render(locale, <Thread allowed id="conv_0001" />)).toContain(t.reply.noWindow);
    // A closed thread keeps its old window time on record; it must not read as still allowed.
    const closed = render(locale, <Thread allowed id="conv_0002" />);
    expect(closed).toContain(t.reply.noWindow);
    expect(closed).not.toContain(allowedUntil);
    expect(render(locale, <Thread allowed id="nope" />)).toContain(t.notFound);
  });
});

describe('inbox list layout (WEB-029)', () => {
  const css = readFileSync(join(__dirname, 'Inbox.module.css'), 'utf8');
  it.each(['en', 'ar'] as const)('keeps both notices in the page header and one heading (%s)', (locale) => {
    const html = render(locale, <ConversationList allowed rows={conversations} />);
    const header = html.match(/<header[^>]*>(.*?)<\/header>/s)?.[1] ?? '';
    const t = (locale === 'ar' ? ar : en).inbox;
    expect(header).toContain(t.sampleNotice);
    expect(header).toContain(t.instagram);
    expect(header.match(/<h1/g)).toHaveLength(1);
  });
  it.each(['en', 'ar'] as const)('gives the denied list the same page header (%s)', (locale) => {
    const html = render(locale, <ConversationList allowed={false} rows={[]} />);
    const inbox = (locale === 'ar' ? ar : en).inbox;
    expect(html.match(/<header[^>]*>(.*?)<\/header>/s)?.[1]).toContain(`>${inbox.title}</h1>`);
    expect(html).toContain(inbox.denied);
  });
  it('gives the search field its own class, whatever its position', () => {
    const html = render('en', <ConversationList allowed rows={conversations} />);
    expect(html).toMatch(/<div class="[^"]*search[^"]*"><label/);
    expect(css).toMatch(/\.search \{\s*grid-column: 1 \/ -1;/);
    expect(css).not.toContain(':first-child');
  });
  it('keeps the sheet free of shadows, with the wide layout on the container and hover for pointers only', () => {
    expect(css).not.toContain('box-shadow');
    expect(css).toContain('@container (min-width: 48rem)');
    expect(css).toMatch(/@media \(hover: hover\) \{\s*\.row:hover/);
  });
});

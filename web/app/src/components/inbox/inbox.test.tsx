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
import { conversations, deliveryOf, maySee, messages, threadOf } from './fixture';
import { ConversationList, Thread } from './InboxViews';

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
  it('lets only the owner in', () => {
    expect(maySee(['owner'])).toBe(true);
    expect(maySee(['sales_rep'])).toBe(false);
    expect(maySee([])).toBe(false);
  });
});

describe.each(['en', 'ar'] as const)('inbox screens (%s)', (locale) => {
  const t = (locale === 'ar' ? ar : en).inbox;
  const all = (allowed: boolean) => [
    <ConversationList key="l" allowed={allowed} rows={conversations} />,
    ...conversations.map((c) => <Thread key={c.conversationId} allowed={allowed} id={c.conversationId} />),
  ];

  it('offers no control that writes or sends', () => {
    for (const el of all(true)) expect(render(locale, el)).not.toMatch(/<(button|input|select|textarea|form)\b/);
  });
  it('shows no contact or message to a role without access', () => {
    for (const el of all(false)) {
      const out = render(locale, el);
      expect(out).toContain(t.denied);
      expect(out).not.toContain('Sample Buyer');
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
  it('says what may be sent on each thread', () => {
    expect(render(locale, <Thread allowed id="conv_0003" />)).toContain(t.reply.blocked);
    expect(render(locale, <Thread allowed id="conv_0001" />)).toContain('<time dateTime="2026-01-01T08:59:58Z">');
    // A closed thread keeps its old window time on record; it must not read as still allowed.
    const closed = render(locale, <Thread allowed id="conv_0002" />);
    expect(closed).toContain(t.reply.noWindow);
    expect(closed).not.toContain(t.reply.window.split('{time}')[0]);
    expect(render(locale, <Thread allowed id="nope" />)).toContain(t.notFound);
  });
});

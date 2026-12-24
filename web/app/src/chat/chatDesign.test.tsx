// WEB-029: chat screen design pass. Presentation contracts on top of the WEB-004 behaviour tests (chat.test.tsx).
import { describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import type { ReactElement } from 'react';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../i18n';
import { ChatScreen } from '../components/chat/ChatScreen';
import { followsStream } from '../chat/follow';
import { ApprovalCard, ChatError, ClarifyPrompt, ConfirmCard } from '../components/chat/Cards';
import { Composer } from '../components/chat/Composer';
import { ActivityList, MessageList, Thinking } from '../components/chat/Messages';
import { createFakePort } from './fake';
import { fixtureScript } from './fixture';
import { parseChatEvent, parseSources, sourceHref } from './events';
import { chatReducer, initialChatState } from './reducer';
import type { ChatEvent, ChatMessage } from './types';

const render = (locale: 'en' | 'ar', node: ReactElement) =>
  renderToString(
    <div dir={locale === 'ar' ? 'rtl' : 'ltr'}>
      <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
        {node}
      </NextIntlClientProvider>
    </div>,
  );
const sheet = readFileSync(join(__dirname, '../components/chat/Chat.module.css'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
const answer: ChatMessage = {
  id: 'm1',
  role: 'assistant',
  text: 'You have 3 open sales orders worth SAR 71,875.00.',
  streaming: false,
  sources: [
    { entity: 'sales_order', id: 'SO-00001' },
    { entity: 'sales_order', id: 'SO-00002' },
  ],
};

describe('source records', () => {
  it('accepts well-formed sources only, deduplicated and capped', () => {
    expect(parseSources([{ entity: 'sales_order', id: 'SO-00001' }, { entity: 'sales_order', id: 'SO-00001' }])).toEqual([{ entity: 'sales_order', id: 'SO-00001' }]);
    expect(parseSources([{ entity: '../admin', id: 'x' }])).toBeNull();
    expect(parseSources([{ entity: 'sales_order', id: 'a/b' }])).toBeNull();
    expect(parseSources([{ entity: 'sales_order', id: 'javascript:alert(1)' }])).toBeNull();
    expect(parseSources(Array.from({ length: 11 }, (_, i) => ({ entity: 'item', id: `ITM-${i}` })))).toBeNull();
    expect(parseChatEvent({ type: 'sources', messageId: 'm1', records: [{ entity: 'item', id: 'ITM-001', url: 'https://e.test' }] })).toEqual({
      type: 'sources',
      messageId: 'm1',
      records: [{ entity: 'item', id: 'ITM-001' }],
    });
    expect(parseChatEvent({ type: 'sources', messageId: 'm1', records: 'SO-1' })).toBeNull();
    expect(sourceHref({ entity: 'sales_order', id: 'SO-00001' })).toBe('/records/sales_order/SO-00001/');
  });
  it('attaches sources to the matching Seshna message only', () => {
    let s = chatReducer(initialChatState(), { kind: 'user_send', id: 'u1', text: 'open orders' });
    const ev = (event: ChatEvent) => (s = chatReducer(s, { kind: 'event', event }));
    ev({ type: 'text_delta', messageId: 'm1', delta: 'Three.' });
    ev({ type: 'sources', messageId: 'm1', records: [{ entity: 'sales_order', id: 'SO-00001' }] });
    ev({ type: 'sources', messageId: 'u1', records: [{ entity: 'sales_order', id: 'SO-00002' }] });
    expect(s.messages.find((m) => m.id === 'm1')?.sources).toHaveLength(1);
    expect(s.messages.find((m) => m.id === 'u1')?.sources).toBeUndefined();
  });
  it('the fixture answer cites its records and answers in the language asked', () => {
    const en = fixtureScript({ text: 'show open orders', mode: 'ask' });
    expect(en.find((e) => e.type === 'sources')).toBeTruthy();
    const ar = fixtureScript({ text: 'ما أوامر البيع المفتوحة؟', mode: 'ask' });
    const text = ar.filter((e) => e.type === 'text_delta').map((e) => (e as { delta: string }).delta).join('');
    expect(text).toMatch(/أوامر/);
  });
});

describe('turns', () => {
  for (const l of ['en', 'ar'] as const) {
    it(`Seshna turns carry the mark and cite records as links; user turns are a pill at the end side (${l})`, () => {
      const out = render(l, <MessageList messages={[{ id: 'u1', role: 'user', text: 'open orders?', streaming: false }, answer]} />);
      expect(out).toMatch(/data-role="assistant"[\s\S]*<svg/);
      expect(out).toMatch(/<li[^>]*data-role="user"[^>]*>(?:(?!<\/li>).)*class="[^"]*userPill/);
      expect(out).not.toMatch(/data-role="user"(?:(?!<\/li>).)*<svg/);
      expect(out).toMatch(/href="\/records\/sales_order\/SO-00001\/?"/);
      expect(out).toMatch(/href="\/records\/sales_order\/SO-00002\/?"/);
      expect(out).toContain(messages[l].chat.sources.label);
      // the link is named by what it shows, so it can be said aloud (WCAG 2.5.3)
      expect(out).not.toMatch(/<a[^>]*aria-label=[^>]*href="\/records|<a[^>]*href="\/records[^>]*aria-label=/);
      expect(out).toContain('<bdi>Seshna</bdi>');
    });
  }
  it('sets figures in tabular numbers and never mirrors them', () => {
    expect(sheet).toMatch(/\.text \{[^}]*font-variant-numeric: tabular-nums/);
    expect(sheet).toMatch(/\.sourceChip \{[^}]*font-variant-numeric: tabular-nums/);
    expect(sheet).not.toMatch(/scaleX|rotateY/);
  });
  it('shows Seshna thinking with the loading mark and a visible label', () => {
    const out = render('en', <Thinking label={messages.en.chat.stream.working} />);
    expect(out).toContain('role="status"');
    expect(out).toContain('Seshna is working');
  });
  it('blinks the streaming caret only when motion is allowed', () => {
    const caret = sheet.slice(sheet.indexOf('@media (prefers-reduced-motion: no-preference)'));
    expect(caret).toMatch(/animation:/);
    expect(sheet.slice(0, sheet.indexOf('@media (prefers-reduced-motion: no-preference)'))).not.toMatch(/animation:/);
  });
});

describe('proposal cards', () => {
  const confirm = { confirmId: 'k1', tool: 'sales_order.update', risk: 'R2' as const, changes: [{ label: 'Status', before: 'Draft', after: 'Confirmed' }] };
  for (const l of ['en', 'ar'] as const) {
    const m = messages[l].chat;
    it(`a confirmation is a drafted proposal with confirm, edit and cancel (${l})`, () => {
      const out = render(l, <ConfirmCard confirm={confirm} onAnswer={() => {}} onEdit={() => {}} />);
      expect(out).toContain('data-status="drafted"');
      expect(out).toContain(messages[l].marks.status.drafted);
      expect(out).toContain(`>${m.confirm.confirm}<`);
      expect(out).toContain(`>${m.confirm.edit}<`);
      expect(out).toContain(`>${m.confirm.cancel}<`);
      expect(out).toContain(m.confirm.note);
      expect(out).toContain(m.confirm.before);
      expect(out).toContain(m.confirm.after);
    });
    it(`a pending approval is a drafted proposal that links to the inbox and cannot be approved here (${l})`, () => {
      const out = render(l, <ApprovalCard approval={{ approvalId: 'a1', tool: 'sales_order.submit', risk: 'R3' }} />);
      expect(out).toContain('data-status="drafted"');
      expect(out).toMatch(/href="\/approvals\/?"/);
      expect(out).not.toContain('<button');
    });
  }
  it('says errors and refusals in plain words, and a clarification comes from Seshna', () => {
    expect(render('en', <ChatError code="forbidden" />)).toContain(messages.en.chat.errors.forbidden);
    expect(render('en', <ChatError code="daily_limit" />)).toContain(messages.en.chat.errors.unknown); // a reason of the online demo alone
    const clarify = render('ar', <ClarifyPrompt clarifyKey="whichPeriod" />);
    expect(clarify).toContain(messages.ar.chat.clarify.whichPeriod);
    expect(clarify).toContain('<svg');
  });
});

describe('composer and empty state', () => {
  it('docks the composer in glass with the send button inside', () => {
    const out = render('en', <Composer mode="ask" running={false} onMode={() => {}} onSend={() => true} onCancel={() => {}} />);
    expect(out).toMatch(/class="[^"]*field[^"]*"[\s\S]*<textarea[\s\S]*<button[^>]*type="submit"/);
    expect(sheet).toMatch(/\.dock \{[^}]*position: sticky/);
    expect(sheet).toMatch(/\.field \{[^}]*backdrop-filter: var\(--glass-filter\)/);
    expect(sheet).not.toMatch(/backdrop-filter: (?!var)/);
  });
  for (const l of ['en', 'ar'] as const) {
    it(`greets with suggested prompts as buttons (${l})`, () => {
      const out = render(l, <ChatScreen port={createFakePort(fixtureScript)} roles={['owner']} />);
      expect(out).toContain(messages[l].chat.empty.title);
      expect(out).toMatch(/<button[^>]*>(?:(?!<\/button>).)*How much cash|<button[^>]*>(?:(?!<\/button>).)*النقد/);
      expect(out).not.toMatch(/>\s*Approve\s*</i);
    });
  }
  it('on phones the greeting starts at the top, so the docked message box covers none of its buttons (WEB-062)', () => {
    const phone = sheet.slice(sheet.indexOf('@media (max-width: 47.9375rem) {'));
    expect(phone).toMatch(/\.empty \{[^}]*margin-block: 0 auto/);
  });
  it('lets go of the message box on a short screen or at 200% zoom', () => {
    expect(sheet).toMatch(/@media \(max-height: 30rem\), \(max-width: 47\.9375rem\) and \(max-height: 36rem\) \{\s*\.dock \{\s*position: relative/);
  });
  it('keeps what takes the focus above the message box clear of it, by the height the screen measures (WEB-062)', () => {
    expect(sheet).toMatch(/\.column :is\(a, button, summary\) \{\s*scroll-margin-block-end: calc\(var\(--dock-block, 0rem\) \+ var\(--hold-block, 0rem\)\);\s*\}/);
  });
  for (const l of ['en', 'ar'] as const) {
    it(`an empty message box follows the page's direction, so its hint starts where the text will (${l})`, () => {
      const out = render(l, <Composer mode="ask" running={false} onMode={() => {}} onSend={() => true} onCancel={() => {}} />);
      expect(/<textarea[^>]*>/.exec(out)?.[0]).not.toContain('dir=');
    });
  }
  it('keeps every size on the foundation roles (no px in the stylesheet)', () => {
    expect(sheet).not.toMatch(/\d+px/);
  });
});

describe('customer-facing words (round 2)', () => {
  const visible = (html: string) => html.replace(/<[^>]+>/g, ' ');
  const confirm = {
    confirmId: 'k1',
    tool: 'sales_order.update',
    risk: 'R2' as const,
    record: { entity: 'sales_order', id: 'SO-00006' },
    changes: [
      { field: 'order_date', label: 'Order date', before: '2026-03-06', after: '2026-03-09' },
      { field: 'state', label: 'Status', before: 'draft', after: 'pending_approval' },
    ],
  };
  it('names the action and record in words, never the tool id or a risk code', () => {
    const en = render('en', <ConfirmCard confirm={confirm} onAnswer={() => {}} />);
    expect(visible(en)).toMatch(/Update sales order\s+SO-00006/);
    expect(visible(en)).toContain(messages.en.chat.risk.confirm);
    expect(visible(en)).not.toMatch(/sales_order\.|\bR[0-4]\b/);
    expect(en).toContain('data-tool="sales_order.update"');
    const ap = render('en', <ApprovalCard approval={{ approvalId: 'a1', tool: 'sales_order.submit', risk: 'R3', record: { entity: 'sales_order', id: 'SO-00002' } }} />);
    expect(visible(ap)).toMatch(/Submit sales order\s+SO-00002/);
    expect(visible(ap)).not.toMatch(/sales_order\.|\bR[0-4]\b/);
    const act = render('ar', <ActivityList steps={[{ callId: 'c', tool: 'sales_order.list', risk: 'R0', outcome: 'ok' }, { callId: 'd', tool: 'made.up', risk: 'R4', outcome: 'denied' }]} />);
    expect(visible(act)).toContain('عرض أوامر البيع');
    expect(visible(act)).toContain(messages.ar.chat.tools.generic);
    expect(visible(act)).not.toMatch(/sales_order|made\.up|\bR[0-4]\b/);
  });
  it('shows field labels and state values from the Blueprint in the reader language', () => {
    const ar = visible(render('ar', <ConfirmCard confirm={confirm} onAnswer={() => {}} />));
    expect(ar).toContain('تاريخ الطلب');
    expect(ar).toContain(messages.ar.chat.confirm.status);
    expect(ar).toContain('مسودة');
    expect(ar).toContain('بانتظار الاعتماد');
    expect(ar).not.toMatch(/Order date|Status|Draft|pending_approval/);
  });
  it('drops a confirmation whose record reference is malformed', () => {
    expect(parseChatEvent({ type: 'confirm_required', confirmId: 'k', tool: 't.u', risk: 'R2', changes: [], record: { entity: 'x', id: '../y' } })).toBeNull();
    expect(parseChatEvent({ type: 'approval_pending', approvalId: 'a', tool: 't.u', risk: 'R3', record: { entity: 'sales_order', id: 'SO-1' } })).toMatchObject({ record: { id: 'SO-1' } });
    expect(parseChatEvent({ type: 'confirm_required', confirmId: 'k', tool: 't.u', risk: 'R2', changes: [{ field: 'Bad Field', label: 'x', before: '', after: '' }] })).toBeNull();
  });
  it('fades the mode names rather than the whole group while a reply runs, so a focused radio keeps its ring', () => {
    const busy = render('en', <Composer mode="ask" running onMode={() => {}} onSend={() => true} onCancel={() => {}} />);
    expect(busy).toMatch(/type="radio"[^>]*\/><span>/);
    expect(sheet).toMatch(/\.modes\[aria-disabled='true'\] \.modeOption > span \{\s*opacity: 0\.6;\s*\}/);
    // Opacity on the group or on the option would fade the outline with it (WCAG 1.4.11 asks 3:1).
    expect(sheet).not.toMatch(/\.(modes|modeOption)[^\s{]* \{[^}]*opacity/);
  });
  it('picks the mode with a segmented radiogroup, one 2px focus ring on the field', () => {
    const out = render('en', <Composer mode="act" running={false} onMode={() => {}} onSend={() => true} onCancel={() => {}} />);
    expect(out).toMatch(/role="radiogroup" aria-label="Mode"/);
    expect(out.match(/type="radio"/g)).toHaveLength(4);
    expect(out.match(/<input[^>]*checked=""[^>]*>/g)?.join('')).toContain('value="act"');
    expect(out).not.toContain('<select');
    expect(sheet).toMatch(/\.field:has\(\.textarea:focus-visible\) \{[^}]*outline: var\(--focus-ring-width\) solid var\(--color-primary\);[^}]*outline-offset: calc\(var\(--border-width\) \* -1\)/);
    expect(sheet).not.toMatch(/\.field:focus-within/);
  });
});

describe('review fixes (line-by-line)', () => {
  const ev = (changes: unknown[]) => ({ type: 'confirm_required', confirmId: 'k', tool: 'sales_order.update', risk: 'R2', changes });
  it('strips bidi controls from a confirmation change line and refuses an oversized value', () => {
    const e = parseChatEvent(ev([{ label: 'Em\u202Eail', before: 'a', after: '\u202Emoc.elpmaxe@ap' }]));
    expect(e).toMatchObject({ changes: [{ label: 'Email', before: 'a', after: 'moc.elpmaxe@ap' }] });
    expect(parseChatEvent(ev([{ label: 'x', before: 'a', after: 'b'.repeat(501) }]))).toBeNull();
  });
  it('offers no Confirm for an action the card cannot name in words', () => {
    const unknownVerb = { confirmId: 'k', tool: 'customer.delete', risk: 'R4' as const, changes: [], record: { entity: 'customer', id: 'CUST-001' } };
    const other = { confirmId: 'k', tool: 'sales_order.update', risk: 'R2' as const, changes: [], record: { entity: 'customer', id: 'CUST-001' } };
    for (const c of [unknownVerb, other]) {
      const out = render('en', <ConfirmCard confirm={c} onAnswer={() => {}} onEdit={() => {}} />);
      expect(out).not.toContain(messages.en.chat.confirm.confirm + '</button>');
      expect(out).toContain(messages.en.chat.confirm.unknownAction);
      expect(out).toContain(messages.en.chat.confirm.cancel + '</button>');
    }
  });
  it('follows the stream only while the reader is at the end of the page', () => {
    expect(followsStream({ innerHeight: 800, scrollY: 1200, scrollHeight: 2000 })).toBe(true);
    expect(followsStream({ innerHeight: 800, scrollY: 400, scrollHeight: 2000 })).toBe(false);
  });
});

describe('the product name in Arabic chat text (PR 373 review M1, ADR-0066)', () => {
  const confirm = { confirmId: 'k1', tool: 'sales_order.update', risk: 'R2' as const, changes: [] };
  const bdi = '<bdi>Seshna</bdi>';
  it('isolates Seshna in the empty state, working label, activity title, clarify title and errors', () => {
    expect(render('ar', <ChatScreen port={createFakePort(fixtureScript)} roles={['owner']} />)).toContain(bdi);
    expect(render('ar', <Thinking label={<span>{'x'}</span>} />)).toContain('role="status"');
    expect(render('ar', <ChatError code="unavailable" />)).toContain(bdi);
    expect(render('ar', <ClarifyPrompt clarifyKey="generic" />)).toContain(bdi);
    expect(render('ar', <ConfirmCard confirm={confirm} onAnswer={() => {}} onEdit={() => {}} />)).toContain(bdi);
    const steps = [{ callId: 'c1', tool: 'sales_order.list', risk: 'R0' as const, outcome: 'running' as const }];
    expect(render('ar', <ActivityList steps={steps} />)).toContain(bdi);
  });
  it('keeps the seven Arabic strings isolated in the message bundle', () => {
    const c = messages.ar.chat;
    for (const s of [c.empty.intro, c.stream.working, c.activity.title, c.confirm.intro, c.confirm.unknownAction, c.clarify.title, c.errors.unavailable]) {
      expect(s).toContain('<brand>Seshna</brand>');
    }
  });
});

describe('touch targets and logical spacing (PR 373 review M2, Low 1)', () => {
  it('sizes the send and stop button to the touch target on both axes on coarse pointers', () => {
    expect(sheet).toMatch(/@media \(pointer: coarse\) \{\s*\.bar \.sendButton \{\s*inline-size: var\(--touch-target\);\s*min-block-size: var\(--touch-target\)/);
  });
  it('sets the composer field padding with logical properties', () => {
    expect(sheet).toMatch(/\.field \{[^}]*padding-block:[^}]*padding-inline:/);
    expect(sheet).not.toMatch(/\.field \{[^}]*\n {2}padding: /);
  });
  it('bumps the tablet rail toggle and collapsed links on coarse pointers', () => {
    const shell = readFileSync(join(__dirname, '../components/shell/Shell.module.css'), 'utf8');
    const q = '@media (pointer: coarse) and (min-width: 48rem) and (max-width: 63.9375rem) {';
    const coarse = shell.slice(shell.indexOf(q), shell.indexOf('\n}\n', shell.indexOf(q)));
    expect(coarse).toMatch(/\.railToggle \{[^}]*inline-size: var\(--touch-target\)/);
    expect(coarse).toMatch(/\.navLink \{[^}]*inline-size: var\(--touch-target\)/);
    // the phone drawer and wide layouts keep full-width links: no other coarse block narrows a collapsed link
    const others = shell.split(q).join('').match(/@media \(pointer: coarse\) \{[\s\S]*?\n\}\n/g) ?? [];
    for (const b of others) expect(b).not.toMatch(/data-rail='collapsed'/);
  });
});

// WEB-004: pure chat layer (reducer, fake port, allow-list) and server-rendered screen in en and ar.
import { describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import type { ReactElement } from 'react';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../i18n';
import { ChatScreen } from '../components/chat/ChatScreen';
import { ApprovalCard, ChatError, ClarifyPrompt, ConfirmCard } from '../components/chat/Cards';
import { Composer } from '../components/chat/Composer';
import { ActivityList, MessageList } from '../components/chat/Messages';
import { createFakePort } from './fake';
import { fixtureScript } from './fixture';
import { parseChatEvent } from './events';
import { chatReducer, initialChatState } from './reducer';
import { suggestionKeys } from './suggestions';
import { composerKeyAction, plainText, textLang } from './text';
import type { ChatEvent, ChatState } from './types';

const render = (locale: 'en' | 'ar', node: ReactElement) =>
  renderToString(
    <div dir={locale === 'ar' ? 'rtl' : 'ltr'}>
      <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
        {node}
      </NextIntlClientProvider>
    </div>,
  );
const fold = (events: ChatEvent[], s: ChatState = { ...initialChatState('act'), run: 'running' }) =>
  events.reduce((acc, event) => chatReducer(acc, { kind: 'event', event }), s);
const port = () => createFakePort(fixtureScript);

describe('screen in both languages', () => {
  for (const l of ['en', 'ar'] as const) {
    const m = messages[l].chat;
    it(`renders the empty state, modes and role suggestions (${l})`, () => {
      const out = render(l, <ChatScreen port={port()} roles={['owner']} />);
      expect(out).toContain(m.title);
      expect(out).toContain(m.suggestions.owner.cash);
      for (const mode of ['discover', 'ask', 'act', 'change'] as const) expect(out).toContain(m.mode[mode].name);
      expect(out).toContain(m.mode.hint);
      expect(out).toContain(m.mode.ask.description); // active mode explained
      expect(out.startsWith(`<div dir="${l === 'ar' ? 'rtl' : 'ltr'}"`)).toBe(true);
      expect(out).not.toMatch(/style="[^"]*(?:left|right)\s*:/);
    });
  }
  it('uses the generic suggestions for an unknown role', () => {
    expect(suggestionKeys(['nobody'])[0]).toBe('generic.what');
    expect(suggestionKeys(['accountant', 'owner'])[0]).toBe('accountant.overdue');
  });
  it('keeps the composer focusable but read-only and offers stop while a run is active', () => {
    const idle = render('en', <Composer mode="ask" running={false} onMode={() => {}} onSend={() => true} onCancel={() => {}} />);
    const busy = render('en', <Composer mode="ask" running onMode={() => {}} onSend={() => true} onCancel={() => {}} />);
    expect(idle).not.toMatch(/<textarea[^>]*(?:disabled|readOnly|aria-disabled)/);
    expect(busy).not.toMatch(/<textarea[^>]*\sdisabled/);
    expect(busy).toMatch(/<textarea[^>]*readOnly/);
    expect(busy).toMatch(/<textarea[^>]*aria-disabled="true"/);
    expect(busy).toContain('>Stop<');
    expect(busy).not.toContain('>Send<');
    expect(idle).toContain('maxLength="4000"');
  });
});

describe('what the service says about a figure or a refusal', () => {
  const said = { ar: 'يشمل الشهر 2026-11 كل مستند من 2026-11-01 إلى 2026-11-30، بما فيهما هذان اليومان. <b>x</b>\u202e [x](http://e.test)', en: 'The month 2026-11 covers 2026-11-01 to 2026-11-30, both days included. <b>x</b> [x](http://e.test)' };
  const month = { ar: 'اختر شهرًا واحدًا.', en: 'Choose one month.' };
  const call = (callId: string): ChatEvent => ({ type: 'tool_call', callId, tool: 'report.run', risk: 'R0' });
  const told = (callId: string, outcome: 'ok' | 'error', text?: typeof said, replaces?: string[]): ChatEvent => ({ type: 'tool_result', callId, outcome, ...(text && { said: text }), ...(replaces && { replaces }) });
  const done: ChatEvent = { type: 'run_finished', outcome: 'done' };
  const lines = (s: ChatState) => s.messages.filter((m) => m.role === 'system').map((m) => m.said!.en);
  const events: ChatEvent[] = [call('c1'), told('c1', 'ok', said), { type: 'text_delta', messageId: 'm1', delta: 'Sales were 100.' }, done];

  it('stands in the conversation under the answer, in the reader\u2019s language, and stays there', () => {
    const s = fold(events);
    expect(s.messages.map((m) => m.role)).toEqual(['assistant', 'system']);
    const later = chatReducer(s, { kind: 'user_send', id: 'u2', text: 'and October?' });
    expect(lines(later)).toEqual([said.en]);
    const en = render('en', <MessageList messages={later.messages} />);
    const ar = render('ar', <MessageList messages={later.messages} />);
    expect(en).toContain('The month ');
    expect(en).not.toContain('يشمل');
    expect(ar).toContain('يشمل الشهر');
    expect(ar).not.toContain('The month');
    for (const out of [en, ar]) {
      expect(out).toContain('<bdi dir="ltr">2026-11-01</bdi>'); // Arabic around it would turn the date round
      expect(out).toContain('&lt;b&gt;');
      expect(out).toContain('[x](http://e.test)'); // a name from the setup is text, never a link
      expect(out).not.toContain('<a ');
      expect(out).not.toContain('\u202e');
    }
  });
  it('is one line per answer: a try the next one settled is not in it, and nothing is shown before the answer is complete', () => {
    const tries = [call('c1'), told('c1', 'error', month), call('c2'), told('c2', 'ok', said, ['c1'])];
    expect(lines(fold(tries))).toEqual([]);
    expect(lines(fold([...tries, done]))).toEqual([said.en]);
    expect(lines(fold([call('c1'), told('c1', 'error', month), call('c2'), told('c2', 'ok', undefined, ['c1']), done]))).toEqual([]);
  });
  it('keeps in that line what was refused and not settled, and says the same thing once', () => {
    const both = fold([call('c1'), told('c1', 'error', month), call('c2'), told('c2', 'ok', said), call('c3'), told('c3', 'error', month), done]);
    expect(lines(both)).toEqual([`${month.en} ${said.en}`]);
    expect(both.messages[0].said!.ar.startsWith(month.ar)).toBe(true);
  });
  it('is shown however the answer ends, once, and never beside the next answer', () => {
    const refused = [call('c1'), told('c1', 'error', month)];
    for (const end of [{ type: 'run_error', code: 'timeout' }, { type: 'run_finished', outcome: 'cancelled' }, { type: 'run_finished', outcome: 'interrupt' }] as ChatEvent[]) {
      const s = fold([...refused, end]);
      expect(lines(s)).toEqual([month.en]);
      expect(lines(fold([done], s))).toEqual([month.en]); // a second end adds nothing
      expect(lines(fold([done], chatReducer(s, { kind: 'user_send', id: 'u2', text: 'and October?' })))).toEqual([month.en]);
    }
    const left = { ...fold(refused), run: 'idle' as const };
    expect(lines(fold([done], chatReducer(left, { kind: 'user_send', id: 'u2', text: 'and October?' })))).toEqual([]);
  });
  it('adds no line when nothing is said', () => {
    expect(fold([call('c1'), told('c1', 'ok'), done]).messages).toEqual([]);
    expect(fold([told('never', 'ok', said), done]).messages).toEqual([]);
  });
  it('is checked like every other event', () => {
    expect(parseChatEvent(events[1])).toEqual(events[1]);
    expect(parseChatEvent({ type: 'tool_result', callId: 'c1', outcome: 'ok', said: { en: 'x' } })).toEqual({ type: 'tool_result', callId: 'c1', outcome: 'ok' });
    expect(parseChatEvent(told('c2', 'ok', said, ['c1']))).toEqual(told('c2', 'ok', said, ['c1']));
  });
});

describe('language of text (A-11)', () => {
  it('detects by script and leaves mixed text to inherit', () => {
    expect(textLang('مرحبا')).toBe('ar');
    expect(textLang('hello 123')).toBe('en');
    expect(textLang('فاتورة INV-001')).toBeUndefined();
    expect(textLang('123')).toBeUndefined();
  });
  it('sets lang on single-language bubbles', () => {
    const out = render('en', <MessageList messages={[{ id: 'a', role: 'assistant', text: 'مرحبا', streaming: false }]} />);
    // dir="auto" on the element that holds the text itself: it skips text inside a <bdi>, which put Arabic on the left
    expect(out).toMatch(/<p [^>]*dir="auto" lang="ar">مرحبا/);
  });
});

describe('text safety', () => {
  it('renders model text as escaped plain text in an isolated bubble', () => {
    const out = render('en', <MessageList messages={[{ id: 'a', role: 'assistant', text: '<img src=x onerror=alert(1)> <a href="https://e.test">x</a> **b**', streaming: false }]} />);
    expect(out).not.toContain('<img');
    expect(out).not.toContain('<a ');
    expect(out).toContain('&lt;img');
    expect(out).toContain('**b**');
    expect(out).toContain('dir="auto"');
    expect(out).toMatch(/<p [^>]*dir="auto" lang="en">&lt;img/);
  });
  it('mixes Arabic and English in one message', () => {
    const out = render('ar', <MessageList messages={[{ id: 'a', role: 'assistant', text: 'Invoice INV-001 مستحقة', streaming: false }]} />);
    expect(out).toContain('Invoice INV-001 مستحقة');
  });
  it('strips bidi overrides and invisible characters', () => {
    expect(plainText('a‮b⁦c​d\u0000e')).toBe('abcde');
    expect(plainText('سطر\nثان')).toBe('سطر\nثان');
  });
});

describe('keyboard', () => {
  it('Enter sends, Shift+Enter and IME composition do not', () => {
    expect(composerKeyAction({ key: 'Enter', shiftKey: false })).toBe('send');
    expect(composerKeyAction({ key: 'Enter', shiftKey: true })).toBe('none');
    expect(composerKeyAction({ key: 'Enter', shiftKey: false, isComposing: true })).toBe('none');
    expect(composerKeyAction({ key: 'Enter', shiftKey: false, keyCode: 229 })).toBe('none');
    expect(composerKeyAction({ key: 'a', shiftKey: false })).toBe('none');
  });
});

describe('flows with the fake port', () => {
  it('send then stream: user message, partial text, done', () => {
    const p = createFakePort(fixtureScript, { manual: true });
    let s: ChatState = initialChatState('ask');
    p.subscribe((event) => (s = chatReducer(s, { kind: 'event', event })));
    s = chatReducer(s, { kind: 'user_send', id: 'u1', text: 'show orders' });
    p.send({ text: 'show orders', mode: 'ask' });
    expect(s.run).toBe('running');
    while (p.step() && !s.messages.some((m) => m.streaming)) {
      /* advance to the first partial text */
    }
    expect(s.messages.at(-1)?.streaming).toBe(true);
    while (p.step()) {
      /* finish */
    }
    expect(s.run).toBe('idle');
    expect(s.messages.at(-1)?.streaming).toBe(false);
    expect(s.activity[0]).toMatchObject({ risk: 'R0', outcome: 'ok' });
  });
  it('ignores a second send while running and cancel ends the run', () => {
    let s = chatReducer(initialChatState(), { kind: 'user_send', id: 'u1', text: 'hi there' });
    s = chatReducer(s, { kind: 'user_send', id: 'u2', text: 'again' });
    expect(s.messages).toHaveLength(1);
    s = chatReducer(s, { kind: 'cancel' });
    expect(s.run).toBe('cancelling');
    s = fold([{ type: 'run_finished', outcome: 'cancelled' }], s);
    expect(s.run).toBe('idle');
    const p = port();
    p.cancel();
    expect(p.cancelled).toBe(1);
  });
  it('act mode asks for confirmation and never confirms by itself', () => {
    const p = port();
    const seen: ChatEvent[] = [];
    p.subscribe((e) => seen.push(e));
    p.send({ text: 'confirm the order', mode: 'act' });
    const s = fold(seen);
    expect(s.confirm?.risk).toBe('R2');
    expect(p.decisions).toEqual([]);
    const out = render('en', <ConfirmCard confirm={s.confirm!} onAnswer={() => {}} />);
    expect(out).toContain('Order date: 2026-03-06 to 2026-03-09'); // WEB-029: fixture fields carry Blueprint ids
    // Q-322: the object written comes from structured fields (record or target), in both languages, never from assistant text.
    const title = (html: string) => html.match(/<h2[^>]*>(.*?)<\/h2>/s)?.[1] ?? '';
    expect(title(out)).toContain('SO-00006');
    const byTarget = { ...s.confirm!, record: undefined, target: 'طلب 12' };
    for (const l of ['en', 'ar'] as const) {
      const html = render(l, <ConfirmCard confirm={byTarget} onAnswer={() => {}} />);
      expect(title(html)).toMatch(/<bdi dir="auto"[^>]*>طلب 12<\/bdi>/);
      expect(html).toContain(`>${messages[l].chat.confirm.confirm}<`);
    }
    // no record and no target: the title names the action only
    const bare = render('en', <ConfirmCard confirm={{ ...s.confirm!, record: undefined, target: undefined }} onAnswer={() => {}} />);
    expect(title(bare)).not.toContain('<bdi');
    // a target that names another object than the record fails closed: Cancel only
    const same = render('en', <ConfirmCard confirm={{ ...s.confirm!, target: 'SO-00006' }} onAnswer={() => {}} />);
    expect(same).toContain('>Confirm<');
    const clash = render('en', <ConfirmCard confirm={{ ...s.confirm!, target: 'SO-1' }} onAnswer={() => {}} />);
    expect(clash).not.toContain('>Confirm<');
    expect(clash).toContain(messages.en.chat.confirm.unknownAction.replace(/<\/?brand>/g, ''));
    const clashAr = render('ar', <ConfirmCard confirm={{ ...s.confirm!, target: 'SO-1' }} onAnswer={() => {}} />);
    expect(clashAr).not.toContain(`>${messages.ar.chat.confirm.confirm}<`);
    expect(clashAr).toContain(`>${messages.ar.chat.confirm.cancel}<`);
    expect(out).toContain('>Confirm<');
    expect(out).toContain('>Cancel<');
    p.respond({ confirmId: s.confirm!.confirmId, accepted: true });
    expect(p.decisions).toHaveLength(1);
  });
  it('approval-required shows sent for approval with a link and no approve button', () => {
    const p = port();
    const seen: ChatEvent[] = [];
    p.subscribe((e) => seen.push(e));
    p.send({ text: 'send for approval', mode: 'act' });
    const s = fold(seen);
    expect(s.approvals).toHaveLength(1);
    expect(s.activity[0].outcome).toBe('pending_approval');
    for (const l of ['en', 'ar'] as const) {
      const out = render(l, <ApprovalCard approval={s.approvals[0]} />);
      expect(out).toContain('href="/approvals"');
      expect(out).not.toContain('<button');
      expect(out).toContain(messages[l].chat.approval.title);
    }
    const full = render('en', <ChatScreen port={p} roles={[]} />);
    expect(full).not.toMatch(/>\s*Approve\s*</i);
  });
  it('abstain shows a clarify prompt and errors map to domain messages', () => {
    const s = fold([{ type: 'abstain', clarifyKey: 'whichPeriod' }]);
    expect(render('en', <ClarifyPrompt clarifyKey={s.clarifyKey!} />)).toContain(messages.en.chat.clarify.whichPeriod);
    // QA-014 review: it sits inside the persistent live region, so it must not be a second live region.
    expect(render('en', <ClarifyPrompt clarifyKey="generic" />)).not.toContain('role="status"');
    expect(render('ar', <ClarifyPrompt clarifyKey="made-up" />)).toContain(messages.ar.chat.clarify.generic);
    const e = fold([{ type: 'run_error', code: 'forbidden' }]);
    expect(e.run).toBe('idle');
    expect(render('ar', <ChatError code={e.errorCode!} />)).toContain(messages.ar.chat.errors.forbidden);
    expect(render('en', <ChatError code="SELECT * FROM x" />)).toContain(messages.en.chat.errors.unknown);
    // OPR-045: an AI charge that is still being checked has its own sentence; it is not a used-up budget.
    const paused = fold([{ type: 'run_error', code: 'ai_charge_unconfirmed' }]);
    for (const l of ['en', 'ar'] as const) expect(render(l, <ChatError code={paused.errorCode!} />)).toContain(messages[l].chat.errors.ai_charge_unconfirmed);
  });
  it('activity list shows tool, risk and outcome only', () => {
    const out = render('en', <ActivityList steps={[{ callId: 'c', tool: 'sales_order.list', risk: 'R1', outcome: 'denied' }]} />);
    expect(out).toContain('sales_order.list');
    expect(out).toContain('R1');
    expect(out).toContain('Not allowed');
  });
});

describe('event allow-list', () => {
  it('drops unknown types and malformed fields', () => {
    const base = { type: 'confirm_required', confirmId: 'k1', tool: 'a.b', risk: 'R2', changes: [] };
    expect(parseChatEvent({ ...base, target: 'SO-1' })).toMatchObject({ target: 'SO-1' });
    expect(parseChatEvent({ ...base, target: 5 })).toBeNull();
    expect(parseChatEvent({ ...base, target: '' })).toBeNull();
    expect(parseChatEvent({ ...base, target: '   ' })).toBeNull();
    expect(parseChatEvent({ ...base, target: 'SO\u202e1' })).toBeNull();
    expect(parseChatEvent({ ...base, target: 'SO\u20661' })).toBeNull();
    expect(parseChatEvent({ ...base, target: 'طلب\u200f 12' })).toMatchObject({ target: 'طلب\u200f 12' });
    for (const c of ['\u200b', '\u200c', '\u200d', '\u2060', '\ufeff', '\u00ad', '\u2028', '\u2029']) {
      expect(parseChatEvent({ ...base, target: `SO${c}1` })).toBeNull(); // invisible characters make look-alike targets
    }
    expect(parseChatEvent({ ...base, target: '  SO-1 ' })).toMatchObject({ target: 'SO-1' }); // the value shown is the value checked
    // target (Q-322, main) and record (WEB-029) travel together; a malformed record still drops the event
    const both = parseChatEvent({ ...base, tool: 'sales_order.update', target: 'SO-1', record: { entity: 'sales_order', id: 'SO-1' } });
    expect(both).toMatchObject({ target: 'SO-1', record: { entity: 'sales_order', id: 'SO-1' } });
    expect(chatReducer(initialChatState(), { kind: 'event', event: both! }).confirm).toMatchObject({ target: 'SO-1', record: { id: 'SO-1' } });
    expect(parseChatEvent({ ...base, target: 'SO-1', record: { entity: 'Sales Order', id: 'SO-1' } })).toBeNull();
    expect(parseChatEvent({ type: 'raw', data: 1 })).toBeNull();
    expect(parseChatEvent({ type: 'html', html: '<b>' })).toBeNull();
    expect(parseChatEvent({ type: 'tool_call', callId: 'c', tool: 't', risk: 'R9' })).toBeNull();
    expect(parseChatEvent(null)).toBeNull();
    expect(parseChatEvent({ type: 'tool_call', callId: 'c', tool: 't', risk: 'R2', args: { secret: 1 } })).toEqual({ type: 'tool_call', callId: 'c', tool: 't', risk: 'R2' });
    expect(parseChatEvent({ type: 'run_finished', outcome: 'done' })).not.toBeNull();
  });
});

describe('engine invisibility', () => {
  it('names no engine in messages or fixture', () => {
    const word = new RegExp(['fra', 'ppe|erp', 'next'].join(''), 'i');
    for (const l of ['en', 'ar'] as const) expect(JSON.stringify(messages[l].chat)).not.toMatch(word);
    expect(JSON.stringify(fixtureScript({ text: 'show orders', mode: 'act' }))).not.toMatch(word);
  });
});

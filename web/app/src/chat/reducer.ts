import type { ChatEvent, ChatMessage, ChatMode, ChatState } from './types';
import { MAX_MESSAGE_LENGTH } from './types';
import { plainText } from './text';

export const initialChatState = (mode: ChatMode = 'ask'): ChatState => ({
  mode,
  run: 'idle',
  messages: [],
  activity: [],
  confirm: null,
  approvals: [],
  clarifyKey: null,
  errorCode: null,
});

export type ChatAction =
  | { kind: 'mode'; mode: ChatMode }
  | { kind: 'user_send'; id: string; text: string }
  | { kind: 'cancel' }
  | { kind: 'confirm_answered' }
  | { kind: 'event'; event: ChatEvent };

export function chatReducer(s: ChatState, a: ChatAction): ChatState {
  switch (a.kind) {
    case 'mode':
      return s.run === 'idle' ? { ...s, mode: a.mode } : s;
    case 'user_send': {
      const text = plainText(a.text).slice(0, MAX_MESSAGE_LENGTH);
      if (s.run !== 'idle' || !text.trim()) return s;
      return {
        ...s,
        run: 'running',
        activity: [],
        confirm: null,
        clarifyKey: null,
        errorCode: null,
        retryAfter: undefined,
        told: undefined,
        messages: [...s.messages, { id: a.id, role: 'user', text, streaming: false }],
      };
    }
    case 'cancel':
      return s.run === 'running' ? { ...s, run: 'cancelling' } : s;
    case 'confirm_answered':
      return { ...s, confirm: null, run: s.run === 'idle' ? 'running' : s.run };
    case 'event':
      return onEvent(s, a.event);
  }
}

/** The messages of an answer that is complete: under it, in one line, what code says about it, the same thing once. */
function completed(s: ChatState): ReadonlyArray<ChatMessage> {
  const messages = s.messages.map((m) => ({ ...m, streaming: false }));
  const told = (s.told ?? []).filter((x, i, all) => all.findIndex((y) => y.said.en === x.said.en) === i);
  if (!told.length) return messages;
  const said = { ar: told.map((x) => x.said.ar).join(' '), en: told.map((x) => x.said.en).join(' ') };
  return [...messages, { id: `said-${told[0].callId}`, role: 'system', text: '', streaming: false, said }];
}

function onEvent(s: ChatState, e: ChatEvent): ChatState {
  switch (e.type) {
    case 'run_started':
      return { ...s, run: s.run === 'cancelling' ? 'cancelling' : 'running' };
    case 'text_delta': {
      const delta = plainText(e.delta);
      const has = s.messages.some((m) => m.id === e.messageId && m.role === 'assistant');
      return {
        ...s,
        messages: has
          ? s.messages.map((m) => (m.id === e.messageId ? { ...m, text: m.text + delta, streaming: true } : m))
          : [...s.messages, { id: e.messageId, role: 'assistant', text: delta, streaming: true }],
      };
    }
    case 'text_end':
      return { ...s, messages: s.messages.map((m) => (m.id === e.messageId ? { ...m, streaming: false } : m)) };
    case 'sources':
      return { ...s, messages: s.messages.map((m) => (m.id === e.messageId && m.role === 'assistant' ? { ...m, sources: e.records } : m)) };
    case 'tool_call':
      return { ...s, activity: [...s.activity, { callId: e.callId, tool: e.tool, risk: e.risk, outcome: 'running' }] };
    case 'tool_result': {
      const activity = s.activity.map((x) => (x.callId === e.callId ? { ...x, outcome: e.outcome } : x));
      if (!s.activity.some((x) => x.callId === e.callId)) return { ...s, activity };
      const told = (s.told ?? []).filter((x) => !e.replaces?.includes(x.callId));
      return { ...s, activity, told: e.said ? [...told, { callId: e.callId, said: { ar: plainText(e.said.ar), en: plainText(e.said.en) } }] : told };
    }
    case 'confirm_required':
      return {
        ...s,
        confirm: {
          confirmId: e.confirmId,
          tool: e.tool,
          risk: e.risk,
          changes: e.changes,
          ...(e.target !== undefined ? { target: e.target } : {}),
          ...(e.record ? { record: e.record } : {}),
        },
      };
    case 'approval_pending':
      return s.approvals.some((x) => x.approvalId === e.approvalId)
        ? s
        : { ...s, approvals: [...s.approvals, { approvalId: e.approvalId, tool: e.tool, risk: e.risk, ...(e.record ? { record: e.record } : {}) }] };
    case 'abstain':
      return { ...s, clarifyKey: e.clarifyKey };
    case 'run_error':
      return { ...s, errorCode: e.code, retryAfter: e.retryAfter, run: 'idle', confirm: null, messages: completed(s), told: undefined };
    case 'run_finished':
      // A run that ends on an interrupt keeps its confirm card; anything else closes the run.
      return { ...s, run: 'idle', messages: completed(s), told: undefined, confirm: e.outcome === 'cancelled' ? null : s.confirm };
  }
}

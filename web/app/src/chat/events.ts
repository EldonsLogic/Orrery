import { plainText } from './text';
import { MAX_SOURCES, RISKS, type ChatEvent, type RiskClass, type Said, type SourceRef, type ToolOutcome } from './types';

const OUTCOMES: ReadonlyArray<ToolOutcome> = ['ok', 'denied', 'error', 'pending_approval'];
const str = (v: unknown, max = 500): v is string => typeof v === 'string' && v.length > 0 && v.length <= max;
// A confirm target is read by a person before they allow a write: not blank, no control characters, no invisible format
// or line/paragraph separator characters (zero-width space, joiner and non-joiner, word joiner, BOM, soft hyphen, U+2028,
// U+2029), and no bidi override or isolate. Only LRM and RLM stay allowed because real Arabic data contains them.
const INVISIBLE = /[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/gu;
const target = (v: unknown): v is string => str(v, 200) && v.trim() !== '' && !v.replace(/[\u200e\u200f]/g, '').match(INVISIBLE);
/** A rate-limit wait the screen can honour: whole seconds, at most five minutes (as `lib/liveData.ts`). */
export const MAX_WAIT = 300;
const isWait = (v: unknown): v is number => Number.isInteger(v) && (v as number) > 0 && (v as number) <= MAX_WAIT;
const risk = (v: unknown): v is RiskClass => (RISKS as ReadonlyArray<unknown>).includes(v);
// Source records: an entity id (Blueprint style) and a record id (document numbers such as SO-00001). Nothing else passes.
const ENTITY = /^[a-z][a-z0-9_]{0,47}$/;
const RECORD = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$/;

/** Validates a source list: at most MAX_SOURCES, each well-formed, duplicates dropped; null when anything is malformed. */
export function parseSources(raw: unknown): SourceRef[] | null {
  if (!Array.isArray(raw) || raw.length > MAX_SOURCES) return null;
  const out: SourceRef[] = [];
  for (const r of raw as unknown[]) {
    const o = r as Record<string, unknown>;
    if (typeof o !== 'object' || o === null || typeof o.entity !== 'string' || typeof o.id !== 'string') return null;
    if (!ENTITY.test(o.entity) || !RECORD.test(o.id)) return null;
    if (!out.some((x) => x.entity === o.entity && x.id === o.id)) out.push({ entity: o.entity, id: o.id });
  }
  return out;
}

/** An optional record reference: undefined when absent, null when malformed (the whole event is then dropped). */
const recordOf = (raw: unknown): SourceRef | undefined | null => {
  if (raw === undefined) return undefined;
  return parseSources([raw])?.[0] ?? null;
};

/** The route of a source record. Both parts are validated above; the id is still encoded. */
export const sourceHref = (s: SourceRef): string => `/records/${s.entity}/${encodeURIComponent(s.id)}/`;

/** A text in both languages, or undefined: a malformed one is left out, and the result itself still counts. */
const parseSaid = (v: unknown): Said | undefined => {
  const o = (typeof v === 'object' && v !== null ? v : {}) as Record<string, unknown>;
  return str(o.ar, 2000) && str(o.en, 2000) ? { ar: o.ar, en: o.en } : undefined;
};

/** `said` and `replaces` of a tool result; what does not fit is left out. */
export const parseTold = (v: { said?: unknown; replaces?: unknown }): { said?: Said; replaces?: ReadonlyArray<string> } => {
  const said = parseSaid(v.said);
  const ids = v.replaces;
  return { ...(said && { said }), ...(Array.isArray(ids) && ids.length > 0 && ids.length <= 100 && ids.every((x) => str(x)) && { replaces: ids as string[] }) };
};

/** Allow-list validator for the wire shape: returns null for unknown types or bad fields (never throws). */
export function parseChatEvent(raw: unknown): ChatEvent | null {
  if (typeof raw !== 'object' || raw === null) return null;
  const e = raw as Record<string, unknown>;
  switch (e.type) {
    case 'run_started':
      return str(e.runId) ? { type: 'run_started', runId: e.runId } : null;
    case 'text_delta':
      return str(e.messageId) && typeof e.delta === 'string' && e.delta.length <= 20000 ? { type: 'text_delta', messageId: e.messageId, delta: e.delta } : null;
    case 'text_end':
      return str(e.messageId) ? { type: 'text_end', messageId: e.messageId } : null;
    case 'sources': {
      const records = str(e.messageId) ? parseSources(e.records) : null;
      return records ? { type: 'sources', messageId: e.messageId as string, records } : null;
    }
    case 'tool_call':
      return str(e.callId) && str(e.tool) && risk(e.risk) ? { type: 'tool_call', callId: e.callId, tool: e.tool, risk: e.risk } : null;
    case 'tool_result':
      return str(e.callId) && OUTCOMES.includes(e.outcome as ToolOutcome) ? { type: 'tool_result', callId: e.callId, outcome: e.outcome as ToolOutcome, ...parseTold(e) } : null;
    case 'confirm_required': {
      if (!str(e.confirmId) || !str(e.tool) || !risk(e.risk) || !Array.isArray(e.changes) || e.changes.length > 50) return null;
      const changes = [];
      for (const c of e.changes as unknown[]) {
        const o = c as Record<string, unknown>;
        if (typeof o !== 'object' || o === null || !str(o.label) || typeof o.before !== 'string' || typeof o.after !== 'string' || o.before.length > 500 || o.after.length > 500) return null;
        const line = { label: plainText(o.label), before: plainText(o.before), after: plainText(o.after) };
        if (o.field !== undefined && !(typeof o.field === 'string' && ENTITY.test(o.field))) return null;
        changes.push(o.field ? { field: o.field as string, ...line } : line);
      }
      if (e.target !== undefined && !target(e.target)) return null;
      const rec = recordOf(e.record);
      if (rec === null) return null;
      return {
        type: 'confirm_required',
        confirmId: e.confirmId,
        tool: e.tool,
        risk: e.risk,
        ...(e.target !== undefined ? { target: (e.target as string).trim() } : {}),
        changes,
        ...(rec ? { record: rec } : {}),
      };
    }
    case 'approval_pending': {
      const rec = recordOf(e.record);
      if (!str(e.approvalId) || !str(e.tool) || !risk(e.risk) || rec === null) return null;
      return { type: 'approval_pending', approvalId: e.approvalId, tool: e.tool, risk: e.risk, ...(rec ? { record: rec } : {}) };
    }
    case 'abstain':
      return str(e.clarifyKey, 100) ? { type: 'abstain', clarifyKey: e.clarifyKey } : null;
    case 'run_error':
      if (!str(e.code, 100)) return null;
      return isWait(e.retryAfter) ? { type: 'run_error', code: e.code, retryAfter: e.retryAfter } : { type: 'run_error', code: e.code };
    case 'run_finished':
      return e.outcome === 'done' || e.outcome === 'interrupt' || e.outcome === 'cancelled' ? { type: 'run_finished', outcome: e.outcome } : null;
    default:
      return null;
  }
}

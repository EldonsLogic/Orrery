/**
 * Wire parser for the notification stream (OPR-027, ADR-0097; shape from services/operate/agui). Everything is
 * untrusted: closed sets, id patterns and the param allow-list are checked again here, and anything else yields
 * null. The wire's `titleKey` and `message` are ignored: titles come from our own catalog. Params are plain text.
 */
export const SURFACES = ['board', 'inbox', 'hr', 'agents'] as const;
const ITEM_KINDS = ['item_created', 'item_updated', 'item_removed', 'mention', 'approval_needed'] as const;
const AGENT_KINDS = [
  'run_done', 'run_drafts', 'run_failed', 'run_capped', 'run_off', 'run_not_allowed', 'run_not_in_country',
  'run_cost_unknown', 'paused_permission', 'paused_budget', 'paused_failures',
] as const;
type Kind = (typeof ITEM_KINDS)[number] | (typeof AGENT_KINDS)[number];
/** Each surface has its own kinds. */
export const KINDS_OF: Record<Surface, readonly Kind[]> = { board: ITEM_KINDS, inbox: ITEM_KINDS, hr: ITEM_KINDS, agents: AGENT_KINDS };
export const SEVERITIES = ['info', 'attention', 'urgent'] as const;
const CHANGES = ['created', 'updated', 'removed'] as const;
const REF_TYPES = ['card', 'thread', 'task', 'leave_request', 'employee', 'expense', 'agent'] as const;
export const PARAMS = ['name', 'label', 'count'] as const;
const MAX_PARAM_CHARS = 200;
const ID = /^[A-Za-z0-9_\-:.]{1,128}$/;
const REF_ID = /^[a-z]{1,8}_[A-Za-z0-9]{1,48}$/;
// The cursor is opaque: only its size and the absence of spaces are checked, and it is never parsed or changed.
const CURSOR = /^[!-~]{1,512}$/;

export type Surface = (typeof SURFACES)[number];
export type Params = Partial<Record<(typeof PARAMS)[number], string>>;
export type Notification = {
  id: string;
  surface: Surface;
  kind: Kind;
  severity: (typeof SEVERITIES)[number];
  change: (typeof CHANGES)[number];
  refType: (typeof REF_TYPES)[number];
  refId: string;
  params: Params;
};
export type Frame =
  | { type: 'started' }
  | { type: 'finished' }
  | { type: 'error'; denied: boolean }
  | { type: 'ping'; cursor: string }
  | { type: 'live'; surface: Surface; cursor: string }
  | { type: 'notification'; item: Notification; cursor: string };

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);
const oneOf = <T extends string>(set: readonly T[], v: unknown): v is T => (set as readonly unknown[]).includes(v);
const matches = (re: RegExp, v: unknown): v is string => typeof v === 'string' && re.test(v);

function parseParams(v: unknown): Params | null {
  if (!isObject(v)) return null;
  const out: Params = {};
  for (const [k, x] of Object.entries(v)) {
    // Length in code points, as the server counts it.
    if (!oneOf(PARAMS, k) || typeof x !== 'string' || [...x].length > MAX_PARAM_CHARS) return null;
    out[k] = x;
  }
  return out;
}

export function parseFrame(raw: unknown): Frame | null {
  if (!isObject(raw)) return null;
  if (raw.type === 'RUN_STARTED') return matches(ID, raw.runId) ? { type: 'started' } : null;
  if (raw.type === 'RUN_FINISHED') return { type: 'finished' };
  if (raw.type === 'RUN_ERROR') return { type: 'error', denied: raw.code === 'permission_denied' }; // its text is never kept or shown
  const v = raw.value;
  if (raw.type !== 'CUSTOM' || !isObject(v) || !matches(CURSOR, v.cursor)) return null;
  const cursor = v.cursor;
  if (raw.name === 'live.ping') return { type: 'ping', cursor };
  const { surface, change, refType, refId } = v;
  if (!oneOf(SURFACES, surface) || !oneOf(CHANGES, change) || !oneOf(REF_TYPES, refType) || !matches(REF_ID, refId)) return null;
  if ((surface === 'agents') !== (refType === 'agent')) return null;
  if (raw.name === 'live.update') return { type: 'live', surface, cursor };
  if (raw.name !== 'notification.new') return null;
  const { id, kind, severity } = v;
  const params = parseParams(v.params);
  if (!matches(ID, id) || !oneOf(KINDS_OF[surface], kind) || !oneOf(SEVERITIES, severity) || !params) return null;
  return { type: 'notification', item: { id, surface, kind, severity, change, refType, refId, params }, cursor };
}

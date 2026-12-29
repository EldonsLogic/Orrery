import { isMatch, isObject, isOneOf, isText, listOf, requestJson, type HttpOptions } from '../lib/liveData';
import type { ActResult, PackPublishPort } from './port';
import { SIGN_ROLES, type PackDraft, type SignRole } from './types';

/**
 * The pack screen over the staff routes (ADR-0150, contracts/pack-publish-routes.json). Off unless the build sets
 * NEXT_PUBLIC_PACKS_LIVE=1: no route serves these paths yet, so with the flag on the screen shows a plain error.
 *
 * An act takes two requests. The code goes to the step-up route once and buys a ticket for one digest, made here from the
 * draft as it is shown. The act then sends that digest and the ticket: no role, no name, no country. The server makes the
 * digest again from its own draft, so a person never signs something else than they saw.
 */
export const packsLive = () => process.env.NEXT_PUBLIC_PACKS_LIVE === '1';

const PACKS = '/v1/staff/packs';
const STEP_UP = '/v1/staff/step-up';
export const CODES = ['PP-001', 'PP-002', 'PP-010', 'PP-011', 'PP-012', 'PP-013', 'PP-014', 'PP-015', 'PP-016', 'PP-017', 'PP-020', 'PP-021', 'PP-022', 'PP-023', 'PP-024', 'PP-025', 'PP-026', 'PP-030', 'PP-031', 'PP-032', 'PP-041', 'PP-063'];

/** The contract's `formats`: the desk saves nothing else, and one draft that does not fit refuses the whole list. */
export const FORMATS = {
  country: /^(SA|AE|EG|QA)$/,
  draftId: /^[A-Za-z0-9_-]{1,64}$/,
  packId: /^[a-z]{2}(_[a-z0-9]+)?$/,
  version: /^(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})$/,
};
const REF = /^[A-Za-z0-9][A-Za-z0-9_.:/@-]{0,255}$/;
const DIGEST = /^sha256:[0-9a-f]{64}$/;
const TIME = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/;
const MAX_VALUE = 1_100_000; // a pack file is at most 1 MiB
/** The contract's `limits`: the desk saves nothing beyond them. A note is counted in characters, not in UTF-16 units. */
export const LIMITS = { noteCharacters: 200, evidence: 100, changes: 10_000 };

const isValue = (v: unknown, there: boolean) => (there ? isText(v, MAX_VALUE) : v === null);
const isEvidence = (e: unknown): e is PackDraft['evidence'][number] => isObject(e) && isMatch(e.id, REF) && isMatch(e.sha256, DIGEST) && isText(e.note, 2 * LIMITS.noteCharacters) && [...e.note].length <= LIMITS.noteCharacters;
const isSignOff = (s: unknown): s is PackDraft['signOffs'][number] =>
  isObject(s) && isOneOf(s.role, SIGN_ROLES) && isMatch(s.signerId, REF) && isText(s.signerName) && isMatch(s.signedAt, TIME);
const isChange = (c: unknown): c is Record<string, string> =>
  isObject(c) && isText(c.file, 40) && isText(c.path, MAX_VALUE) && isOneOf(c.op, ['added', 'removed', 'changed']) &&
  isValue(c.before, c.op !== 'added') && isValue(c.after, c.op !== 'removed') && isOneOf(c.class, ['statutory', 'product_choice']);

/** One draft of the server's answer, or null when any part of it is not what was agreed. */
function draftOf(v: unknown): PackDraft | null {
  if (!isObject(v)) return null;
  const ok = isMatch(v.id, FORMATS.draftId) && isMatch(v.country, FORMATS.country) && isMatch(v.packId, FORMATS.packId) && isMatch(v.version, FORMATS.version) &&
    isMatch(v.baseVersion, FORMATS.version) && isMatch(v.baseDigest, DIGEST) && typeof v.basePublished === 'boolean' && isMatch(v.statementDigest, DIGEST) &&
    (v.changeKind === 'urgent' ? isMatch(v.reviewRef, REF) : v.changeKind === 'scheduled' && v.reviewRef === null) &&
    isOneOf(v.status, ['draft', 'published', 'withdrawn']) && (v.publishedAt === null || isMatch(v.publishedAt, TIME)) &&
    (v.myRole === null || isOneOf(v.myRole, SIGN_ROLES)) && listOf(v.evidence, isEvidence, LIMITS.evidence) && listOf(v.signOffs, isSignOff, 2) && listOf(v.changes, isChange, LIMITS.changes);
  if (!ok) return null;
  const { publishedAt, changes, ...rest } = v as unknown as Omit<PackDraft, 'changes'> & { changes: ReadonlyArray<Record<string, string>> };
  const shown = changes.map(({ file, path, op, before, after, class: kind }) => ({ path: file, field: path, op, before, after, class: kind }));
  return { ...rest, changes: shown as PackDraft['changes'], ...(publishedAt ? { publishedAt } : {}) };
}

/** What the person has on screen, in the order of `packpublish/stepup.py`. */
const shown = (d: PackDraft) => [
  d.id, d.country, d.packId, d.version, d.baseVersion, d.baseDigest, d.changeKind, d.reviewRef, d.statementDigest,
  d.evidence.map((e) => [e.id, e.sha256, e.note]),
  d.changes.map((c) => [c.path, c.field, c.op, c.before, c.after, c.class]),
];

async function hex(value: unknown): Promise<string> {
  const sum = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(JSON.stringify(value)));
  return [...new Uint8Array(sum)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

type Binding = { action: string; target: string; digest: string };
export const signOffBinding = async (d: PackDraft, role: SignRole): Promise<Binding> =>
  ({ action: 'packs.sign_off', target: d.id, digest: await hex(['packs.sign_off/v1', shown(d), role]) });
export const publishBinding = async (d: PackDraft): Promise<Binding> => {
  const who = d.signOffs.map((s) => [s.role, s.signerId, s.signedAt]).sort((a, b) => (a[0] < b[0] ? -1 : 1));
  return { action: 'packs.publish', target: d.id, digest: await hex(['packs.publish/v1', shown(d), who]) };
};

/** A refusal before anything was asked to change. */
const early = (code: string) => (code.startsWith('PP-') || code.startsWith('step_up_') ? code : code === 'denied' ? 'PP-017' : 'unavailable');

export function createHttpPort(opts: HttpOptions = {}): PackPublishPort {
  const act = async (path: string, binding: Binding, code: string, status: string): Promise<ActResult> => {
    const paid = await requestJson(STEP_UP, opts, ['step_up_failed', 'step_up_locked'], { code, ...binding });
    if (!paid.ok) return { ok: false, code: early(paid.code) };
    if (!isObject(paid.body) || !isMatch(paid.body.ticket, /^[0-9a-f]{64}$/)) return { ok: false, code: 'unavailable' };
    const done = await requestJson(`${PACKS}/${path}/${binding.target}`, opts, CODES, { digest: binding.digest, ticket: paid.body.ticket });
    if (done.ok) return isObject(done.body) && done.body.status === status ? { ok: true } : { ok: false, code: 'PP-041' };
    // The request went out. Without a clear refusal nobody here knows whether it went through.
    return { ok: false, code: ['network', 'other'].includes(done.code) ? 'PP-041' : done.code === 'bad_request' ? 'PP-001' : early(done.code) };
  };
  return {
    live: true,
    list: async () => {
      const a = await requestJson(`${PACKS}/drafts`, opts, CODES);
      if (!a.ok) return { ok: false, code: early(a.code) };
      const me = isObject(a.body) ? a.body.me : null;
      const raw = isObject(a.body) ? a.body.drafts : null;
      const drafts = Array.isArray(raw) ? raw.map(draftOf) : [null];
      // One bad part refuses all: half a list could hide a change that somebody is about to sign.
      if (!isObject(me) || !isMatch(me.staffId, REF) || drafts.includes(null)) return { ok: false, code: 'unavailable' };
      return { ok: true, me: { staffId: me.staffId }, drafts: drafts as PackDraft[] };
    },
    signOff: async (draft, role, code) => act('sign-off', await signOffBinding(draft, role), code, 'signed'),
    publish: async (draft, code) => {
      const r = await act('publish', await publishBinding(draft), code, 'published');
      // Two sign-offs are on screen and the server misses one: a sign-off stopped counting since the list was read.
      return !r.ok && r.code === 'PP-012' && draft.signOffs.length === 2 ? { ok: false, code: 'PP-020' } : r;
    },
  };
}

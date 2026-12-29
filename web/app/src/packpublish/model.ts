import type { ListResult, PackPublishPort } from './port';
import { SIGN_ROLES, type Me, type PackDraft, type SignRole } from './types';

/** What the confirm step did. A success is its own kind, so an error code can never be mistaken for one. */
export type PendingAction = { kind: 'sign'; role: SignRole } | { kind: 'publish' };
export type Outcome = { kind: 'signed' } | { kind: 'published' } | { kind: 'error'; code: string };

/** Runs one confirmed action through the port. Fails closed: only an explicit `ok: true` is a success; a refusal keeps
 *  its code, anything else (a throw, a rejection, a malformed answer) is `unavailable`. */
export async function performAction(port: PackPublishPort, draft: PackDraft, action: PendingAction, code = ''): Promise<Outcome> {
  try {
    const res = action.kind === 'sign' ? await port.signOff(draft, action.role, code) : await port.publish(draft, code);
    if (res && res.ok === true) return { kind: action.kind === 'sign' ? 'signed' : 'published' };
    if (res && res.ok === false && typeof res.code === 'string' && res.code) return { kind: 'error', code: res.code };
  } catch {
    /* falls through to unavailable */
  }
  return { kind: 'error', code: 'unavailable' };
}

/** Refusals that say the list on screen is old, or that nobody knows yet whether the act went through: read it again. */
const READ_AGAIN = ['PP-016', 'PP-020', 'PP-021', 'PP-023', 'PP-024', 'PP-025', 'PP-026', 'PP-041'];

type ConfirmDeps = {
  port: PackPublishPort; draft: PackDraft; code?: string; pending: PendingAction | null; busy: boolean;
  /** False once the detail was cleaned up: none of its state is set after that. A success still calls onDone. */
  isActive: () => boolean;
  setBusy: (b: boolean) => void; setPending: (p: PendingAction | null) => void; setOutcome: (o: Outcome) => void;
  onDone: () => void;
};

/** What the confirm button does. A refusal clears the pending action and reloads only for `READ_AGAIN`; a confirm that
 *  finishes after the detail was cleaned up sets no detail state, but a success still calls onDone. */
export async function runConfirm(d: ConfirmDeps): Promise<void> {
  if (!d.pending || d.busy) return;
  d.setBusy(true);
  const result = await performAction(d.port, d.draft, d.pending, d.code);
  // A success always tells the screen (its own loader decides whether it may refresh the list); only this detail's own state is guarded.
  if (d.isActive()) {
    d.setBusy(false);
    d.setPending(null);
    d.setOutcome(result);
  }
  if (result.kind !== 'error' || READ_AGAIN.includes(result.code)) d.onDone();
}

/** Loads the list. Only the newest call may deliver, none after `stop`, and none starts after `stop`. */
export function createReloader(list: () => Promise<ListResult>, deliver: (r: ListResult) => void) {
  let latest = 0;
  let active = false;
  const reload = () => {
    if (!active) return;
    const mine = ++latest;
    const give = (r: ListResult) => { if (active && mine === latest) deliver(r); };
    list().then(give).catch(() => give({ ok: false, code: 'unavailable' }));
  };
  return {
    reload,
    start: () => { active = true; reload(); },
    stop: () => { active = false; latest += 1; },
  };
}

/** The message key for an error code: the code itself when the messages have a sentence for it, else `other`. */
export const outcomeMessageKey = (code: string, errors: Record<string, string>): string =>
  Object.prototype.hasOwnProperty.call(errors, code) && code !== 'other' && /^(PP-\d+|unavailable|step_up_failed|step_up_locked)$/.test(code) ? code : 'other';

export const stageIcon = (s: DraftStage): string =>
  s === 'published' ? '✓' : s === 'withdrawn' ? '×' : s === 'ready' ? '●' : s === 'needs_one' ? '◐' : '○';

export type SlotWhy = 'signed' | 'published' | 'withdrawn' | 'not_your_role' | 'same_person';
export type Slot = { role: SignRole; signedBy: string | null; signedAt: string | null; canSign: boolean; why: SlotWhy | null };

/** One slot per required sign-off. canSign mirrors the server's visible rules; the server still decides. Deny by default. */
export function slots(draft: PackDraft, me: Me): Slot[] {
  return SIGN_ROLES.map((role) => {
    const done = draft.signOffs.find((s) => s.role === role);
    const base = { role, signedBy: done?.signerName ?? null, signedAt: done?.signedAt ?? null };
    if (done) return { ...base, canSign: false, why: 'signed' as const };
    if (draft.status !== 'draft') return { ...base, canSign: false, why: draft.status };
    if (draft.signOffs.some((s) => s.signerId === me.staffId)) return { ...base, canSign: false, why: 'same_person' as const };
    if (draft.myRole !== role) return { ...base, canSign: false, why: 'not_your_role' as const };
    return { ...base, canSign: true, why: null };
  });
}

export type PublishWhy = 'published' | 'withdrawn' | 'missing_signoff' | 'same_person' | 'not_signer';
export type PublishState = { enabled: true } | { enabled: false; reason: PublishWhy };

/** Publish is offered only when both roles signed, by two different people, and the user is one of the signers
 *  (the server requires the publishing actor to be one of the two). */
export function publishState(draft: PackDraft, me: Me): PublishState {
  if (draft.status !== 'draft') return { enabled: false, reason: draft.status };
  const roles = draft.signOffs.map((s) => s.role).sort().join();
  if (draft.signOffs.length !== 2 || roles !== [...SIGN_ROLES].sort().join()) return { enabled: false, reason: 'missing_signoff' };
  if (draft.signOffs[0].signerId === draft.signOffs[1].signerId) return { enabled: false, reason: 'same_person' };
  if (!draft.signOffs.some((s) => s.signerId === me.staffId)) return { enabled: false, reason: 'not_signer' };
  return { enabled: true };
}

export type DraftStage = 'published' | 'withdrawn' | 'ready' | 'needs_one' | 'needs_two';
export const stageOf = (d: PackDraft): DraftStage =>
  d.status !== 'draft' ? d.status : d.signOffs.length >= 2 ? 'ready' : d.signOffs.length === 1 ? 'needs_one' : 'needs_two';

export const stageTone = (s: DraftStage): 'success' | 'warning' | 'neutral' =>
  s === 'published' ? 'success' : s === 'ready' ? 'warning' : 'neutral';

export const countClasses = (d: PackDraft) => ({
  statutory: d.changes.filter((c) => c.class === 'statutory').length,
  productChoice: d.changes.filter((c) => c.class === 'product_choice').length,
});

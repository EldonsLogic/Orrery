import { SIGN_ROLES, type Me, type PackDraft, type SignRole } from './types';

export type SlotWhy = 'signed' | 'published' | 'not_your_role' | 'same_person';
export type Slot = { role: SignRole; signedBy: string | null; signedAt: string | null; canSign: boolean; why: SlotWhy | null };

/** One slot per required sign-off. canSign mirrors the server's visible rules; the server still decides. Deny by default. */
export function slots(draft: PackDraft, me: Me): Slot[] {
  return SIGN_ROLES.map((role) => {
    const done = draft.signOffs.find((s) => s.role === role);
    const base = { role, signedBy: done?.signerName ?? null, signedAt: done?.signedAt ?? null };
    if (done) return { ...base, canSign: false, why: 'signed' as const };
    if (draft.status !== 'draft') return { ...base, canSign: false, why: 'published' as const };
    if (!me.roles.includes(role)) return { ...base, canSign: false, why: 'not_your_role' as const };
    if (draft.signOffs.some((s) => s.signerId === me.staffId)) return { ...base, canSign: false, why: 'same_person' as const };
    return { ...base, canSign: true, why: null };
  });
}

export type PublishWhy = 'published' | 'missing_signoff' | 'same_person' | 'not_signer';
export type PublishState = { enabled: true } | { enabled: false; reason: PublishWhy };

/** Publish is offered only when both roles signed, by two different people, and the user is one of the signers
 *  (the server requires the publishing actor to be one of the two). */
export function publishState(draft: PackDraft, me: Me): PublishState {
  if (draft.status !== 'draft') return { enabled: false, reason: 'published' };
  const roles = draft.signOffs.map((s) => s.role).sort().join();
  if (draft.signOffs.length !== 2 || roles !== [...SIGN_ROLES].sort().join()) return { enabled: false, reason: 'missing_signoff' };
  if (draft.signOffs[0].signerId === draft.signOffs[1].signerId) return { enabled: false, reason: 'same_person' };
  if (!draft.signOffs.some((s) => s.signerId === me.staffId)) return { enabled: false, reason: 'not_signer' };
  return { enabled: true };
}

export type DraftStage = 'published' | 'ready' | 'needs_one' | 'needs_two';
export const stageOf = (d: PackDraft): DraftStage =>
  d.status === 'published' ? 'published' : d.signOffs.length >= 2 ? 'ready' : d.signOffs.length === 1 ? 'needs_one' : 'needs_two';

export const stageTone = (s: DraftStage): 'success' | 'warning' | 'neutral' =>
  s === 'published' ? 'success' : s === 'ready' ? 'warning' : 'neutral';

export const countClasses = (d: PackDraft) => ({
  statutory: d.changes.filter((c) => c.class === 'statutory').length,
  productChoice: d.changes.filter((c) => c.class === 'product_choice').length,
});

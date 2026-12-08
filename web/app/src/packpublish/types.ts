/** Mirrors what the staff publishing workflow (services/control-plane/packpublish) shows a person: a draft with its diff,
 *  evidence and sign-offs. No seal, key or digest is shown here; the server checks those. */
export const SIGN_ROLES = ['market_accountant', 'founder'] as const;
export type SignRole = (typeof SIGN_ROLES)[number];
export type ChangeClass = 'statutory' | 'product_choice';
export type ChangeKind = 'scheduled' | 'urgent';
export type DraftStatus = 'draft' | 'published';

export type PackChange = { path: string; field: string; before: string; after: string; class: ChangeClass };
export type EvidenceRef = { id: string; note: string };
export type SignOff = { role: SignRole; signerId: string; signerName: string; signedAt: string };

export type PackDraft = {
  id: string;
  country: 'SA' | 'AE' | 'EG' | 'QA';
  packId: string;
  version: string;
  baseVersion: string;
  changeKind: ChangeKind;
  /** The mandatory follow-up review of an urgent change; null for a scheduled one. */
  reviewRef: string | null;
  status: DraftStatus;
  evidence: ReadonlyArray<EvidenceRef>;
  changes: ReadonlyArray<PackChange>;
  signOffs: ReadonlyArray<SignOff>;
  publishedAt?: string;
};

/** Who is looking: which sign-off roles the server's roster gives this staff user (never decided in the browser). */
export type Me = { staffId: string; roles: ReadonlyArray<SignRole> };

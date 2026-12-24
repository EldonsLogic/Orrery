/** Mirrors what the staff publishing workflow (services/control-plane/packpublish) shows a person: a draft with its diff,
 *  evidence and sign-offs. No seal, key or digest is shown here; the server checks those. */
export const SIGN_ROLES = ['market_accountant', 'founder'] as const;
export type SignRole = (typeof SIGN_ROLES)[number];
export type ChangeClass = 'statutory' | 'product_choice';
export type ChangeKind = 'scheduled' | 'urgent';
/** A withdrawn version was published and taken back: it is neither signed nor published again. */
export type DraftStatus = 'draft' | 'published' | 'withdrawn';

/** One changed value as text. `before` is null for a value that was added, `after` for one that was removed. */
export type PackChange = { path: string; field: string; op: 'added' | 'removed' | 'changed'; before: string | null; after: string | null; class: ChangeClass };
export type EvidenceRef = { id: string; note: string; sha256: string };
export type SignOff = { role: SignRole; signerId: string; signerName: string; signedAt: string };

export type PackDraft = {
  id: string;
  country: 'SA' | 'AE' | 'EG' | 'QA';
  packId: string;
  version: string;
  baseVersion: string;
  baseDigest: string;
  /** False when this country has no published version to compare with: the changes are then not the whole pack. */
  basePublished: boolean;
  statementDigest: string;
  changeKind: ChangeKind;
  /** The mandatory follow-up review of an urgent change; null for a scheduled one. */
  reviewRef: string | null;
  status: DraftStatus;
  evidence: ReadonlyArray<EvidenceRef>;
  changes: ReadonlyArray<PackChange>;
  signOffs: ReadonlyArray<SignOff>;
  publishedAt?: string;
  /** The role the server's roster gives this person for this country (never decided in the browser), or null. */
  myRole: SignRole | null;
};

/** Who is looking. */
export type Me = { staffId: string };

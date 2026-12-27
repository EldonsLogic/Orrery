import { fixtureDrafts, FIXTURE_ME, FIXTURE_NOW_ISO, type FakeMe } from './fixture';
import type { Me, PackDraft, SignRole } from './types';

/**
 * The only way the screen reads or changes anything: an injected interface with two implementations, the in-memory one
 * below (the default) and the staff routes in `httpPort.ts` (ADR-0150, off unless the build switches it on).
 * The SERVER decides everything that counts: the role from its roster, two different people, the code, the draft and the
 * audit entry. The screen only guesses the outcome so that a person is not offered a button that is certain to fail.
 * Both acts take the draft as it is shown, because that is what the person agrees to.
 * Error codes are internal; the screen shows a sentence per code (`console.packs.errors`).
 */
export type PackCode = string;
export type ListResult = { ok: true; me: Me; drafts: ReadonlyArray<PackDraft> } | { ok: false; code: PackCode };
export type ActResult = { ok: true } | { ok: false; code: PackCode };

export type PackPublishPort = {
  list: () => Promise<ListResult>;
  /** True for the real service: the confirm step then asks for a code and the sample note is gone. */
  live?: boolean;
  signOff: (draft: PackDraft, role: SignRole, code: string) => Promise<ActResult>;
  publish: (draft: PackDraft, code: string) => Promise<ActResult>;
};

/** In-memory fake that applies the same visible rules as the server, on invented drafts. Nothing leaves the page. */
export function createFakePort(me: FakeMe = FIXTURE_ME, seed: ReadonlyArray<PackDraft> = fixtureDrafts): PackPublishPort {
  let drafts: PackDraft[] = seed.map((d) => ({ ...d, signOffs: [...d.signOffs] }));
  const find = (id: string) => drafts.find((d) => d.id === id);
  const update = (id: string, fn: (d: PackDraft) => PackDraft) => {
    drafts = drafts.map((d) => (d.id === id ? fn(d) : d));
  };
  return {
    list: async () => ({ ok: true, me: { staffId: me.staffId }, drafts: drafts.map((d) => ({ ...d, myRole: me.roles[0] ?? null })) }),
    signOff: async ({ id }, role) => {
      const d = find(id);
      if (!d || d.status !== 'draft') return { ok: false, code: 'PP-020' };
      if (!me.roles.includes(role)) return { ok: false, code: 'PP-010' };
      if (d.signOffs.some((s) => s.signerId === me.staffId)) return { ok: false, code: 'PP-011' };
      if (d.signOffs.some((s) => s.role === role)) return { ok: false, code: 'PP-012' };
      update(id, (x) => ({
        ...x,
        signOffs: [...x.signOffs, { role, signerId: me.staffId, signerName: me.staffId, signedAt: FIXTURE_NOW_ISO }],
      }));
      return { ok: true };
    },
    publish: async ({ id }) => {
      const d = find(id);
      if (!d || d.status !== 'draft') return { ok: false, code: 'PP-020' };
      const roles = d.signOffs.map((s) => s.role).sort().join();
      if (d.signOffs.length !== 2 || roles !== 'founder,market_accountant') return { ok: false, code: 'PP-012' };
      if (d.signOffs[0].signerId === d.signOffs[1].signerId) return { ok: false, code: 'PP-011' };
      update(id, (x) => ({ ...x, status: 'published', publishedAt: FIXTURE_NOW_ISO }));
      return { ok: true };
    },
  };
}

export const fixturePort: PackPublishPort = createFakePort();

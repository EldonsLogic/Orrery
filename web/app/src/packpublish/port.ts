import { fixtureDrafts, FIXTURE_ME, FIXTURE_NOW_ISO } from './fixture';
import type { Me, PackDraft, SignRole } from './types';

/**
 * The only way the screen reads or changes anything. An injected interface and an in-memory fake, no backend.
 * REAL WIRING GOES HERE (a later row, through the gateway with the staff token): list reads the drafts, signOff asks for
 * the MFA step-up and the signer's own signature and calls `PackPublisher.sign_off`, publish calls `PackPublisher.publish`.
 * The SERVER enforces the roster, two different people, MFA freshness, the signatures and the audit write. The screen
 * only guesses the outcome so that a person is not offered a button that is certain to fail.
 * Error codes are internal; the screen shows a sentence per code (`console.packs.errors`).
 */
export type PackCode = string;
export type ListResult = { ok: true; me: Me; drafts: ReadonlyArray<PackDraft> } | { ok: false; code: PackCode };
export type ActResult = { ok: true } | { ok: false; code: PackCode };

export type PackPublishPort = {
  list: () => Promise<ListResult>;
  signOff: (draftId: string, role: SignRole) => Promise<ActResult>;
  publish: (draftId: string) => Promise<ActResult>;
};

/** In-memory fake that applies the same visible rules as the server, on invented drafts. Nothing leaves the page. */
export function createFakePort(me: Me = FIXTURE_ME, seed: ReadonlyArray<PackDraft> = fixtureDrafts): PackPublishPort {
  let drafts: PackDraft[] = seed.map((d) => ({ ...d, signOffs: [...d.signOffs] }));
  const find = (id: string) => drafts.find((d) => d.id === id);
  const update = (id: string, fn: (d: PackDraft) => PackDraft) => {
    drafts = drafts.map((d) => (d.id === id ? fn(d) : d));
  };
  return {
    list: async () => ({ ok: true, me, drafts }),
    signOff: async (id, role) => {
      const d = find(id);
      if (!d || d.status !== 'draft') return { ok: false, code: 'PP-020' };
      if (!me.roles.includes(role)) return { ok: false, code: 'PP-010' };
      if (d.signOffs.some((s) => s.signerId === me.staffId)) return { ok: false, code: 'PP-011' };
      if (d.signOffs.some((s) => s.role === role)) return { ok: false, code: 'PP-012' };
      update(id, (x) => ({
        ...x,
        signOffs: [...x.signOffs, { role, signerId: me.staffId, signerName: role === 'founder' ? 'Founder (you)' : 'Accountant (you)', signedAt: FIXTURE_NOW_ISO }],
      }));
      return { ok: true };
    },
    publish: async (id) => {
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

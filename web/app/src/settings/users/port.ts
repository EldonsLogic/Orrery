// WEB-010: who is in the workspace. Who holds which role is runtime data, not Blueprint (ADR-0007 item 9), so it comes
// through a port. Read only: there is no write method until the gateway has one. The fake holds synthetic people.
import type { Loc } from '../../blueprint/types';

export type Member = { id: string; name: Loc; roleIds: ReadonlyArray<string>; status: 'active' | 'invited' | 'suspended' };
export interface UsersPort {
  load(): Promise<ReadonlyArray<Member>>;
}

// The sample names below ship in the bundle for every caller, which is fine only because they are made up. A live
// port must load people only after the gateway has checked the caller.

/** The first id is the fixture session's person (lib/session). */
export const sampleMembers: ReadonlyArray<Member> = [
  { id: 'person-fixture-synthetic', name: { en: 'Sample Person', ar: 'شخص تجريبي' }, roleIds: ['owner'], status: 'active' },
  { id: 'sample-2', name: { en: 'Sample Manager', ar: 'مدير تجريبي' }, roleIds: ['general_manager'], status: 'active' },
  { id: 'sample-3', name: { en: 'Sample Seller', ar: 'بائع تجريبي' }, roleIds: ['sales_rep'], status: 'active' },
  { id: 'sample-4', name: { en: 'Sample Keeper', ar: 'أمين تجريبي' }, roleIds: ['warehouse_keeper'], status: 'invited' },
  { id: 'sample-5', name: { en: 'Sample Accountant', ar: 'محاسب تجريبي' }, roleIds: ['accountant', 'general_manager'], status: 'active' },
];

export const createFakeUsersPort = (members: ReadonlyArray<Member> = sampleMembers): UsersPort => ({ load: async () => members });

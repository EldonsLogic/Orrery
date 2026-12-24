// WEB-010: the menu entry and the sample screen follow the server's rule (ADR-0159 item 2): an owner or an administrator.
import { describe, expect, it } from 'vitest';
import { fixtureBlueprint } from '../../blueprint/fixture';
import type { Blueprint } from '../../blueprint/types';
import { canManageUsers } from './access';

const may = (bp: Blueprint, ...roleIds: string[]) => canManageUsers(bp, { roleIds });

describe('canManageUsers', () => {
  it('allows a role that is an administrator or the owner, and nobody else', () => {
    const plain: Blueprint = { ...fixtureBlueprint, roles: fixtureBlueprint.roles.map((r) => ({ ...r, isAdmin: false })) };
    const seller: Blueprint = { ...plain, roles: plain.roles.map((r) => ({ ...r, isAdmin: r.id === 'sales_rep' })) };
    expect([may(plain, 'owner'), may(plain, 'sales_rep'), may(seller, 'sales_rep'), may(plain, 'accountant', 'general_manager')]).toEqual([true, false, true, false]);
  });
  it('refuses no role and a role the Blueprint does not have', () => {
    expect([may(fixtureBlueprint), may(fixtureBlueprint, 'admin'), may(fixtureBlueprint, 'ghost')]).toEqual([false, false, false]);
  });
});

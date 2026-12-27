// Deny by default, by the rule the server applies to this list (ADR-0159 item 2): an owner or an administrator, by a
// role for the whole workspace. The contract has no separate "manage people" right (ADR-0007 item 12 speaks of invite permission), so none is
// made up here. This check only hides the menu entry and the sample screen; on the real port the server decides.
import type { Blueprint, Caller } from '../../blueprint/types';

export const canManageUsers = (bp: Blueprint, caller: Caller): boolean =>
  bp.roles.some((r) => (r.isAdmin === true || r.function === 'owner') && r.scope.type === 'company' && caller.roleIds.includes(r.id));

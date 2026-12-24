// Deny by default, by the same rule as the other settings screens: a role with isAdmin === true. The contract has no
// separate "manage people" right (ADR-0007 item 12 speaks of invite permission), so none is made up here.
// TODO(partner lane, gateway): the gateway must enforce this on read and write; this check only hides.
export { canEditBranding as canManageUsers } from '../branding/access';

// Document templates are tenant branding, so the same rule as Settings > Branding applies: only a role of the active
// tenant's Blueprint with isAdmin === true may change them (contracts/blueprint.schema.json). This decides the menu item
// and what the fake port answers; with the real port the server says who may change them, on every read and every save.
import { canEditBranding } from '../branding/access';

export const canEditDocumentTemplates = canEditBranding;

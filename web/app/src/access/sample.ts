// WEB-011: the sample company's applied plan, joined from the samples its screens already show. Invented; no real company.
// The sample Blueprint has no module part, so the modules of the sample screens are switched on here, each with the `read`
// right a real plan has to give its roles as well. The contract knows no inbox and no payroll module: a real plan can
// switch neither on, so both stay closed there.
import { fixtureBlueprint } from '../blueprint/fixture';
import { crm } from '../components/crm/fixture';
import { manufacturing } from '../components/manufacturing/fixture';
import { marketing } from '../components/marketing/fixture';
import { payrollRoles } from '../components/payroll/fixture';
import { projectsFixture } from '../components/projects/fixture';
import { NEW_COMPANY, type SessionClaims } from '../lib/session';
import { fixtureData } from '../records/fixture/rows';
import { fixtureDefinitions } from '../reports/fixture';
import type { PlanModule } from './plan';

const same = (...ids: string[]) => Object.fromEntries(ids.map((id) => [id, id]));
const modules: Record<string, PlanModule> = {
  crm: { entities: same('opportunity', 'lead'), roles: crm.roles },
  projects: { entities: same('project', 'task'), roles: { manage: ['owner'], work: ['sales_rep'] }, views: projectsFixture.views },
  manufacturing: { entities: same('work_order', 'bom'), roles: manufacturing.roles },
  marketing: { entities: same('campaign', 'email_campaign'), roles: marketing.roles },
  inbox: { entities: same('conversation'), roles: { manage: ['owner'] } },
  payroll: { entities: same('payroll_run'), roles: { manage: payrollRoles.approve, work: payrollRoles.salaries, view: payrollRoles.view } },
};
/** What the server's figures count besides the invoices (metrics/registry.py), and what the start page shows besides. The sample Blueprint has none of them, and without them nobody would get a figure or see what waits. */
const COUNTED = ['credit_note', 'payment', 'purchase_order', 'purchase_invoice'];
const readsOf = (roleId: string) => [...(['owner', 'accountant'].includes(roleId) ? COUNTED : []), ...moduleReads(roleId)];
const moduleReads = (roleId: string) =>
  Object.values(modules).filter((m) => Object.values(m.roles).some((ids) => ids.includes(roleId))).flatMap((m) => Object.values(m.entities));

/** An export tool for each record type, as toolapi/generate.py makes one: for the roles with the right to export. The records fixture leaves them out. */
const exportTools = fixtureData.entities.filter((e) => e.kind !== 'child').map((e) => ({
  name: `${e.id}.export`, entity: e.id, requires: { roles: fixtureBlueprint.roles.filter((r) => r.permissions?.some((p) => p.entity === e.id && p.actions.includes('export'))).map((r) => r.id) },
}));

export const samplePlan = {
  roles: fixtureBlueprint.roles.map((r) => ({ ...r, permissions: [...(r.permissions ?? []), ...readsOf(r.id).map((entity) => ({ entity, actions: ['read'] }))] })),
  // The added record types have no tools, so no record page opens for them.
  entities: [...fixtureData.entities, ...[...COUNTED, ...Object.values(modules).flatMap((m) => Object.values(m.entities))].map((id) => ({ id, kind: 'document', pluralLabels: {}, fields: [] }))],
  tools: [...fixtureData.tools, ...exportTools],
  modules,
  reports: fixtureDefinitions,
};

/** What a server would answer for a sample company: its plan, or that there is none yet and that this person signed the company up. */
export const sampleAnswer = (claims: SessionClaims): unknown => (claims.tenantId === NEW_COMPANY ? { applied: false, firstOwner: true } : samplePlan);

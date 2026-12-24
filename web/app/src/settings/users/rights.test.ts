// WEB-010: the reader of rights, run over the sample Blueprint and the trading template's own roles, flows and rules.
import { describe, expect, it } from 'vitest';
import template from '../../../../../services/discovery/templates/trading-distribution/blueprint.template.json';
import roles from '../../../../../services/discovery/templates/trading-distribution/parts/roles.json';
import workflows from '../../../../../services/discovery/templates/trading-distribution/parts/workflows.json';
import { fixtureBlueprint } from '../../blueprint/fixture';
import type { Blueprint } from '../../blueprint/types';
import { rightsOf } from './rights';

const trading = { ...fixtureBlueprint, roles, workflows, approvals: template.approvals } as unknown as Blueprint;
const alone = (bp: Blueprint, role: string) => rightsOf(bp, role).alone.flatMap((a) => a.steps.map((s) => s.id));
const waiting = (bp: Blueprint, role: string) => rightsOf(bp, role).approval;
const step = (bp: Blueprint, role: string, id: string) => waiting(bp, role).find((w) => w.step === id);

describe.each([
  ['sample', fixtureBlueprint],
  ['trading template', trading],
] as const)('no "on their own" where a rule asks for another person (%s)', (_, bp) => {
  it.each(bp.roles.map((r) => r.id))('%s', (role) => {
    const rules = bp.approvals ?? [];
    const asksAnother = (id?: string) => {
      const rule = rules.find((r) => r.id === id);
      return !!rule && !rule.steps.every((s) => s.approverRole === role);
    };
    for (const a of rightsOf(bp, role).alone) {
      const flow = bp.workflows?.find((w) => w.entity === a.entity);
      for (const s of a.steps) {
        const move = flow!.transitions.find((t) => t.id === s.id)!;
        expect(asksAnother(move.approval), s.id).toBe(false);
        expect(flow!.transitions.some((t) => t.from === move.to && t.approval), s.id).toBe(false);
        // Cancelling a held record reverses it, which the Blueprint cannot rule out.
        expect(move.to === 'cancelled' && move.from !== 'draft', s.id).toBe(false);
      }
      if (!flow) for (const action of a.actions) expect(rules.some((r) => r.appliesTo.entity === a.entity && r.appliesTo.action === action), `${a.entity}.${action}`).toBe(false);
    }
  });
});

describe('the trading template', () => {
  it('a large order, a discount and a large purchase wait for the approver the rule names', () => {
    expect(step(trading, 'owner', 'approve_large')).toMatchObject({ approvers: ['general_manager'] });
    expect(step(trading, 'owner', 'approve_discount')).toMatchObject({ approvers: ['general_manager'] });
    expect(step(trading, 'owner', 'approve_po')).toMatchObject({ approvers: ['general_manager', 'owner'] });
    expect(step(trading, 'general_manager', 'approve_po')).toMatchObject({ approvers: ['general_manager', 'owner'] });
    expect(step(trading, 'sales_rep', 'submit_large')).toMatchObject({ from: 'draft', approvers: ['general_manager'], selfApproval: false });
    expect(alone(trading, 'sales_rep')).toContain('submit_small');
  });

  it('the accountant’s postings the tool set says nothing about may need an approval', () => {
    expect(alone(trading, 'accountant')).not.toContain('submit_invoice');
    expect(step(trading, 'accountant', 'submit_invoice')).toMatchObject({ maybe: true });
    for (const entity of ['purchase_invoice', 'payment']) {
      expect(waiting(trading, 'accountant')).toContainEqual(expect.objectContaining({ entity, action: 'submit', maybe: true }));
      expect(rightsOf(trading, 'accountant').alone.find((a) => a.entity === entity)).toBeUndefined();
    }
  });

  it('the only approver a rule names acts alone, on other people’s requests', () => {
    const steps = rightsOf(trading, 'general_manager').alone.find((a) => a.entity === 'sales_order')!.steps;
    expect(steps.find((s) => s.id === 'approve_large')).toMatchObject({ othersOnly: true, from: 'pending_approval' });
    // Once the tool set has facts about the entity; without them the decision may need an approval.
    expect(waiting(trading, 'accountant')).toContainEqual(expect.objectContaining({ entity: 'credit_note', action: 'approve', maybe: true }));
    const facts = [{ name: 'credit_note.get', entity: 'credit_note', risk_class: 'R0' }];
    const note = rightsOf(trading, 'accountant', facts).alone.find((a) => a.entity === 'credit_note')!;
    expect(note.theirs).toEqual(['approve']);
    expect(note.actions).not.toContain('approve');
    expect(waiting(trading, 'branch_sales_manager')).toContainEqual(expect.objectContaining({ entity: 'credit_note', action: 'submit', approvers: ['accountant'] }));
  });

  it('cancelling an issued invoice or a sent order may need an approval', () => {
    for (const role of ['owner', 'general_manager']) {
      for (const id of ['cancel_invoice', 'cancel_approved', 'cancel_po_ordered']) expect(step(trading, role, id)).toMatchObject({ maybe: true });
    }
  });
});

describe('rules the sample does not carry', () => {
  const rule = (entity: string, action: string) => ({ id: 'r', labels: {}, appliesTo: { entity, action }, steps: [{ order: 1, approverRole: 'owner' }] });

  it('a rule on a bare action counts beside a workflow too', () => {
    const bp = { ...fixtureBlueprint, approvals: [rule('sales_order', 'update')] };
    expect(rightsOf(bp, 'sales_rep').alone.find((a) => a.entity === 'sales_order')!.actions).not.toContain('update');
    expect(waiting(bp, 'sales_rep')).toContainEqual(expect.objectContaining({ entity: 'sales_order', action: 'update', approvers: ['owner'] }));
  });

  it('a step that carries a rule waits for its approver', () => {
    const bp: Blueprint = {
      ...fixtureBlueprint,
      approvals: [rule('sales_order', 'submit')],
      workflows: fixtureBlueprint.workflows!.map((w) => ({ ...w, transitions: w.transitions.map((t) => (t.id === 'deliver' ? { ...t, approval: 'r' } : t)) })),
    };
    expect(step(bp, 'warehouse_keeper', 'deliver')).toMatchObject({ approvers: ['owner'] });
    expect(alone(bp, 'warehouse_keeper')).not.toContain('deliver');
  });

  it('a cancel rule beside a workflow is not read, so no step there is certain', () => {
    const bp = { ...fixtureBlueprint, approvals: [...fixtureBlueprint.approvals!, rule('sales_order', 'cancel')] };
    expect(alone(bp, 'sales_rep')).toEqual([]);
    expect(step(bp, 'sales_rep', 'cancel_draft')).toMatchObject({ maybe: true });
  });

  it('a step the tool set marks R4 takes a second person', () => {
    const tools = [{ name: 'sales_order.transition', entity: 'sales_order', transitions: [{ id: 'deliver', risk_class: 'R4' }] }];
    const waits = rightsOf(fixtureBlueprint, 'warehouse_keeper', tools).approval;
    expect(waits).toContainEqual(expect.objectContaining({ step: 'deliver', approvers: [], selfApproval: false }));
    expect(waits.find((w) => w.step === 'deliver')!.maybe).toBeUndefined();
  });

  it('a step behind an approval id that names no rule may need an approval', () => {
    const bp: Blueprint = {
      ...fixtureBlueprint,
      approvals: [],
      workflows: fixtureBlueprint.workflows!.map((w) => ({ ...w, transitions: w.transitions.map((t) => (t.id === 'approve_large' ? { ...t, approval: 'missing' } : t)) })),
    };
    expect(alone(bp, 'sales_rep')).toContain('submit_small');
    expect(alone(bp, 'sales_rep')).not.toContain('submit_large');
    expect(step(bp, 'sales_rep', 'submit_large')).toMatchObject({ maybe: true });
  });

  it('a posting with no limit rule of its own may need an approval', () => {
    const bp = { ...fixtureBlueprint, roles: [{ ...fixtureBlueprint.roles[0]!, id: 'x', permissions: [{ entity: 'payment', actions: ['submit' as const] }] }] };
    const tools = [{ name: 'payment.submit', entity: 'payment', risk_class: 'R3', effects: { ledger: true } }];
    expect(rightsOf(bp, 'x', tools).alone).toEqual([]);
    expect(rightsOf(bp, 'x', tools).approval).toContainEqual(expect.objectContaining({ entity: 'payment', action: 'submit', maybe: true }));
  });

  it('issuing a tax invoice is marked as posting', () => {
    expect(rightsOf(fixtureBlueprint, 'accountant').alone.find((a) => a.entity === 'sales_invoice')!.posts).toBe(true);
  });
});

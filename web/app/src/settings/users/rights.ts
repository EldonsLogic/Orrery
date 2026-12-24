// WEB-010: one role's rights, read straight from the Blueprint for display. It decides nothing: the gateway does.
import type { Blueprint, BpApproval, BpGuard } from '../../blueprint/types';
import toolSet from '../../records/fixture/tools.json';

export type Seen = { entity: string; hidden: ReadonlyArray<string>; readOnly: ReadonlyArray<string> };
export type Alone = { entity: string; actions: ReadonlyArray<string>; steps: ReadonlyArray<{ id: string; guards: ReadonlyArray<BpGuard>; othersOnly: boolean }> };
export type Waits = { entity: string; step?: string; action?: string; guards: ReadonlyArray<BpGuard>; approvers: ReadonlyArray<string>; selfApproval: boolean };
export type Rights = { see: ReadonlyArray<Seen>; alone: ReadonlyArray<Alone>; approval: ReadonlyArray<Waits> };

/** With a workflow these actions are shown as the named steps the role may take, not as bare words. */
const BY_STEP = ['submit', 'cancel', 'approve'];
type Rule = BpApproval & { selfApproval?: boolean };
/** R4 (for one, reversing posted history) always takes a second person, whatever the Blueprint says
 * (docs/security/action-policy-table.md section 4). The class comes from the record screens' tool set. */
const isR4 = (entity: string, action: string) => toolSet.tools.some((t) => t.name === `${entity}.${action}` && t.risk_class === 'R4');

export function rightsOf(bp: Blueprint, roleId: string): Rights {
  const permissions = bp.roles.find((r) => r.id === roleId)?.permissions ?? [];
  const rules: ReadonlyArray<Rule> = bp.approvals ?? [];
  const waits: Waits[] = [];
  const waiting = (entity: string, rule: Rule, rest: Pick<Waits, 'step' | 'action' | 'guards'>) =>
    waits.push({ entity, ...rest, approvers: [...new Set(rule.steps.map((s) => s.approverRole))], selfApproval: rule.selfApproval === true });

  const alone = permissions.flatMap((p): Alone[] => {
    const flow = bp.workflows?.find((w) => w.entity === p.entity);
    const steps: Alone['steps'][number][] = [];
    for (const move of flow?.transitions ?? []) {
      if (!move.allowedRoles.includes(roleId)) continue;
      // A move into a state that an approval step leads out of waits for that approval.
      const next = flow!.transitions.find((t) => t.from === move.to && t.approval);
      const rule = rules.find((r) => r.id === next?.approval);
      if (rule) waiting(p.entity, rule, { step: move.id, guards: move.guards ?? [] });
      else steps.push({ id: move.id, guards: move.guards ?? [], othersOnly: rules.find((r) => r.id === move.approval)?.selfApproval === false });
    }
    const actions = p.actions.filter((a) => {
      if (a === 'read') return false;
      if (flow) return !BY_STEP.includes(a);
      const rule = rules.find((r) => r.appliesTo.entity === p.entity && r.appliesTo.action === a);
      if (rule) waiting(p.entity, rule, { action: a, guards: rule.conditions ?? [] });
      else if (isR4(p.entity, a)) waits.push({ entity: p.entity, action: a, guards: [], approvers: [], selfApproval: false });
      return !rule && !isR4(p.entity, a);
    });
    return actions.length || steps.length ? [{ entity: p.entity, actions, steps }] : [];
  });
  const see = permissions.filter((p) => p.actions.includes('read')).map((p) => ({ entity: p.entity, hidden: p.hiddenFields ?? [], readOnly: p.readOnlyFields ?? [] }));
  return { see, alone, approval: waits };
}

// WEB-010: one role's rights, read straight from the Blueprint for display. It decides nothing: the gateway does.
// Risk class and ledger effect come from a tool set, by default the record screens' one, which covers the sample
// Blueprint only: the live port must pass its own, and a step missing from it is not thereby safe to do alone.
// A submit or cancel rule that no step of a workflow names cannot be placed on a step, and a cancellation of a held
// record may be a reversal the Blueprint does not mark: both show as "may need an approval".
import type { Blueprint, BpApproval, BpGuard } from '../../blueprint/types';
import toolSet from '../../records/fixture/tools.json';

export type Seen = { entity: string; hidden: ReadonlyArray<string>; readOnly: ReadonlyArray<string> };
export type Step = { id: string; from: string; guards: ReadonlyArray<BpGuard>; othersOnly: boolean };
/** `theirs` are done on other people's requests only; `posts` means issuing writes to the ledger. */
export type Alone = { entity: string; actions: ReadonlyArray<string>; theirs: ReadonlyArray<string>; steps: ReadonlyArray<Step>; posts: boolean };
export type Waits = { entity: string; step?: string; from?: string; action?: string; guards: ReadonlyArray<BpGuard>; approvers: ReadonlyArray<string>; selfApproval: boolean; maybe?: true };
export type Rights = { see: ReadonlyArray<Seen>; alone: ReadonlyArray<Alone>; approval: ReadonlyArray<Waits> };
export type ToolFacts = { name: string; entity?: string; risk_class?: string; effects?: { ledger?: boolean }; transitions?: ReadonlyArray<{ id: string; risk_class?: string }> };

/** With a workflow these actions are shown as the named steps the role may take, not as bare words. */
const BY_STEP = ['submit', 'cancel', 'approve'];
type Rule = BpApproval & { selfApproval?: boolean };

export function rightsOf(bp: Blueprint, roleId: string, tools: ReadonlyArray<ToolFacts> = toolSet.tools): Rights {
  const permissions = bp.roles.find((r) => r.id === roleId)?.permissions ?? [];
  const rules: ReadonlyArray<Rule> = bp.approvals ?? [];
  const soleApprover = (rule: Rule) => rule.steps.every((s) => s.approverRole === roleId);
  const tool = (entity: string, action: string) => tools.find((t) => t.name === `${entity}.${action}`);
  // R4 (for one, reversing posted history) always takes a second person, whatever the Blueprint says
  // (docs/security/action-policy-table.md section 4).
  const isR4 = (entity: string, action: string) => tool(entity, action)?.risk_class === 'R4';
  const isR4Move = (entity: string, id: string) =>
    tools.some((t) => t.entity === entity && t.transitions?.some((m) => m.id === id && (t.risk_class === 'R4' || m.risk_class === 'R4')));

  const waits: Waits[] = [];
  const waiting = (entity: string, asked: ReadonlyArray<Rule>, rest: Pick<Waits, 'step' | 'from' | 'action' | 'guards'>) =>
    waits.push({ entity, ...rest, approvers: [...new Set(asked.flatMap((r) => r.steps.map((s) => s.approverRole)))], selfApproval: asked.every((r) => r.selfApproval === true) });
  const second = (entity: string, rest: Pick<Waits, 'step' | 'from' | 'action' | 'guards' | 'maybe'>) =>
    waits.push({ entity, ...rest, approvers: [], selfApproval: false });

  const alone = permissions.flatMap((p): Alone[] => {
    const flow = bp.workflows?.find((w) => w.entity === p.entity);
    const own = rules.filter((r) => r.appliesTo.entity === p.entity);
    const unplaced = own.some((r) => BY_STEP.includes(r.appliesTo.action) && !flow?.transitions.some((t) => t.approval === r.id));
    const steps: Step[] = [];
    for (const move of flow?.transitions ?? []) {
      if (!move.allowedRoles.includes(roleId)) continue;
      const named = rules.find((r) => r.id === move.approval);
      // A move into a state that an approval step leads out of waits for that approval.
      const after = flow!.transitions.filter((t) => t.from === move.to && t.approval).map((t) => rules.find((r) => r.id === t.approval));
      const asked = named && !soleApprover(named) ? [named] : after.filter((r): r is Rule => !!r);
      const rest = { step: move.id, from: move.from, guards: move.guards ?? [] };
      const held = flow!.states.find((s) => s.id === move.from)?.kind !== 'initial';
      if (asked.length) waiting(p.entity, asked, rest);
      else if (isR4Move(p.entity, move.id)) second(p.entity, rest);
      else if ((move.approval && !named) || after.length || unplaced || (move.to === 'cancelled' && held)) second(p.entity, { ...rest, maybe: true });
      else steps.push({ id: move.id, from: move.from, guards: rest.guards, othersOnly: named?.selfApproval === false });
    }
    const actions: string[] = [];
    const theirs: string[] = [];
    for (const a of p.actions) {
      if (a === 'read' || (flow && BY_STEP.includes(a))) continue;
      // Without a workflow, `approve` is the decision any rule of the entity asks for.
      const asked = own.filter((r) => a === 'approve' || r.appliesTo.action === a);
      if (a === 'approve' && asked.length && asked.every(soleApprover)) (asked.every((r) => r.selfApproval === true) ? actions : theirs).push(a);
      else if (asked.length) waiting(p.entity, asked, { action: a, guards: asked.length === 1 ? asked[0]!.conditions ?? [] : [] });
      else if (isR4(p.entity, a)) second(p.entity, { action: a, guards: [] });
      else actions.push(a);
    }
    const posts = actions.includes('submit') && tool(p.entity, 'submit')?.effects?.ledger === true;
    return actions.length || theirs.length || steps.length ? [{ entity: p.entity, actions, theirs, steps, posts }] : [];
  });
  const see = permissions
    .filter((p) => p.actions.includes('read'))
    // A locked field says something only to a role that can write the record at all.
    .map((p) => ({ entity: p.entity, hidden: p.hiddenFields ?? [], readOnly: p.actions.some((a) => a === 'create' || a === 'update') ? p.readOnlyFields ?? [] : [] }));
  return { see, alone, approval: waits };
}

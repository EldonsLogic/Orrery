// Deny by default: a tool the set does not contain, or the caller's roles do not allow, yields nothing.
import type { Caller, ToolDef } from './types';

export const toolFor = (tools: ReadonlyArray<ToolDef>, entity: string, verb: string): ToolDef | undefined =>
  tools.find((t) => t.name === `${entity}.${verb}` && t.entity === entity);

export const roleAllows = (roles: ReadonlyArray<string>, caller: Caller): boolean =>
  roles.some((r) => caller.roleIds.includes(r));

/** The tool exists in the set and at least one of the caller's roles may call it. */
export const usable = (tool: ToolDef | undefined, caller: Caller): tool is ToolDef =>
  tool !== undefined && roleAllows(tool.requires.roles, caller);

/** The fields one check covers; only `has` is offered so "every field" needs no field list. */
export type FieldSet = { has: (fieldId: string) => boolean };
const EVERY_FIELD: FieldSet = { has: () => true };

type AccessMap = Readonly<Record<string, ReadonlyArray<string>>>;
const isMap = (m: unknown): m is AccessMap => typeof m === 'object' && m !== null;

/**
 * Fail closed (WEB-054): a tool that exists but carries no `field_access` map of this kind covers every field, since
 * the contract puts `field_access` on every entity tool. A tool that does not exist has no say (the caller cannot use
 * it). Several roles: hidden or read-only for any of the caller's roles means hidden or read-only; a role with no entry
 * in the map has nothing listed.
 */
const fieldsFor = (tools: ReadonlyArray<ToolDef | undefined>, caller: Caller, key: 'hidden_by_role' | 'read_only_by_role'): FieldSet => {
  const maps = tools.filter((t): t is ToolDef => t !== undefined).map((t) => t.field_access?.[key]);
  if (!maps.every(isMap)) return EVERY_FIELD;
  return new Set(maps.flatMap((m) => caller.roleIds.flatMap((r) => m[r] ?? [])));
};

export const hiddenFields = (tools: ReadonlyArray<ToolDef | undefined>, caller: Caller): FieldSet => fieldsFor(tools, caller, 'hidden_by_role');

export const readOnlyFields = (tools: ReadonlyArray<ToolDef | undefined>, caller: Caller): FieldSet => fieldsFor(tools, caller, 'read_only_by_role');

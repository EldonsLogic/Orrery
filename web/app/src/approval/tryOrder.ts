// WEB-062: "Try your plan" asks the host who must approve an order or a discount. The host reads the plan the owner
// approved and works out the answer; this file only carries the question there and checks the shape of what comes back.
import { parseOrigins, type Origins } from '../blueprint/origins';
import { patientFetch } from '../demo/patient';
import { access, type LiveServices } from '../lib/live';

type Names = { en: string; ar: string };
/** `id` only when two roles of the plan have the same name. */
export type TryRole = Names & { id?: string };
export type TryStep = { role: TryRole; hours: number | null; then: TryRole | null };
export const TRY_KINDS = ['sales_order', 'discount', 'purchase_order'] as const;
export type TryKind = (typeof TRY_KINDS)[number];
/** `rules` names the lines of the plan that decide; none means that the plan has no rule on this. `origins`: where the lines of this very plan came from. */
export type TryAnswer = { kind: TryKind; amount: string; currency: string | null; limit: string | null; steps: ReadonlyArray<TryStep>; rules: ReadonlyArray<Names>; origins: Origins };
export const TRY_ERRORS = ['amount', 'percent', 'not_approved'] as const;
export type TryError = (typeof TRY_ERRORS)[number] | 'generic';

const names = (v: unknown): v is Names => typeof v === 'object' && v !== null && typeof (v as Names).en === 'string' && typeof (v as Names).ar === 'string';
const role = (v: unknown): v is TryRole => names(v) && ((v as TryRole).id === undefined || typeof (v as TryRole).id === 'string');
const text = (v: unknown) => v === null || typeof v === 'string';
const step = (v: unknown): v is TryStep => {
  if (typeof v !== 'object' || v === null) return false;
  const s = v as TryStep;
  return role(s.role) && ((s.then === null && s.hours === null) || (role(s.then) && typeof s.hours === 'number'));
};
const answer = (v: Record<string, unknown> | null, kind: TryKind): v is Omit<TryAnswer, 'origins'> & { ok: true } =>
  v?.ok === true && v.kind === kind && typeof v.amount === 'string' && text(v.currency) && text(v.limit) && Array.isArray(v.steps) && v.steps.every(step) &&
  Array.isArray(v.rules) && v.rules.every(names) && (v.rules.length > 0 || v.steps.length === 0);

export async function tryOrder(live: LiveServices, kind: TryKind, typed: string): Promise<TryAnswer | TryError> {
  try {
    const { headers, credentials } = await access(live);
    const res = await patientFetch(`${live.url}/v1/discovery/try`, {
      method: 'POST',
      headers: { ...headers, 'content-type': 'application/json' },
      body: JSON.stringify(kind === 'discount' ? { kind, percent: typed } : { kind, amount: typed }),
      cache: 'no-store',
      credentials,
      redirect: 'error',
    });
    const body = (await res.json().catch(() => null)) as Record<string, unknown> | null;
    if (res.ok) {
      const origins = parseOrigins(body);
      return answer(body, kind) && origins ? { ...body, origins } : 'generic';
    }
    const code = (body?.error as { code?: unknown } | undefined)?.code;
    return TRY_ERRORS.find((c) => c === code) ?? 'generic';
  } catch {
    return 'generic';
  }
}

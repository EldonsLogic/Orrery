// WEB-062: "Try your plan" asks the host who must approve an order of the typed amount. The host reads the plan the owner
// approved and works out the answer; this file only carries the amount there and checks the shape of what comes back.
import { access, type LiveServices } from '../lib/live';

type Names = { en: string; ar: string };
export type TryStep = { role: Names; hours: number | null; then: Names | null };
export type TryAnswer = { amount: string; currency: string | null; limit: string | null; steps: ReadonlyArray<TryStep> };
export const TRY_ERRORS = ['amount', 'not_approved'] as const;
export type TryError = (typeof TRY_ERRORS)[number] | 'generic';

const names = (v: unknown): v is Names => typeof v === 'object' && v !== null && typeof (v as Names).en === 'string' && typeof (v as Names).ar === 'string';
const text = (v: unknown) => v === null || typeof v === 'string';
const step = (v: unknown): v is TryStep => {
  if (typeof v !== 'object' || v === null) return false;
  const s = v as TryStep;
  return names(s.role) && ((s.then === null && s.hours === null) || (names(s.then) && typeof s.hours === 'number'));
};
const answer = (v: Record<string, unknown> | null): v is TryAnswer & { ok: true } =>
  v?.ok === true && typeof v.amount === 'string' && text(v.currency) && text(v.limit) && Array.isArray(v.steps) && v.steps.every(step);

export async function tryOrder(live: LiveServices, amount: string): Promise<TryAnswer | TryError> {
  try {
    const { headers, credentials } = await access(live);
    const res = await fetch(`${live.url}/v1/discovery/try`, {
      method: 'POST',
      headers: { ...headers, 'content-type': 'application/json' },
      body: JSON.stringify({ amount }),
      cache: 'no-store',
      credentials,
      redirect: 'error',
    });
    const body = (await res.json().catch(() => null)) as Record<string, unknown> | null;
    if (res.ok) return answer(body) ? body : 'generic';
    const code = (body?.error as { code?: unknown } | undefined)?.code;
    return TRY_ERRORS.find((c) => c === code) ?? 'generic';
  } catch {
    return 'generic';
  }
}

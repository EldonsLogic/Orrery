// WEB-062: where each line of the plan came from, as the demo host sends it beside the draft and the review.
import type { Loc } from './types';

export const ORIGIN_STATUSES = ['said', 'held', 'assumed', 'missing'] as const; // the order on the screen
export type OriginStatus = (typeof ORIGIN_STATUSES)[number];
// around: what stands before and after the quote in the owner's sentence; needs: what must change, or be checked, first
export type OriginRow = { id: string; status: OriginStatus; value: Loc | null; quote?: string; around?: [string, string]; needs?: 'vat' | 'vat_check' | 'no_vat' };
export type Origins = { rows: ReadonlyArray<OriginRow>; canCorrect: boolean };

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);
const row = (v: unknown): v is OriginRow =>
  isObject(v) &&
  typeof v.id === 'string' &&
  ORIGIN_STATUSES.includes(v.status as OriginStatus) &&
  (v.value === null || (isObject(v.value) && typeof v.value.en === 'string' && typeof v.value.ar === 'string')) &&
  (v.quote === undefined || typeof v.quote === 'string') &&
  (v.around === undefined || (Array.isArray(v.around) && v.around.length === 2 && v.around.every((x) => typeof x === 'string'))) &&
  (v.needs === undefined || v.needs === 'vat' || v.needs === 'vat_check' || v.needs === 'no_vat');

/** The list, or null when it is missing or malformed: half a list could hide an assumed line. */
export function parseOrigins(body: unknown): Origins | null {
  if (!isObject(body) || !Array.isArray(body.origins) || !body.origins.every(row)) return null;
  return { rows: body.origins, canCorrect: body.canCorrect === true };
}

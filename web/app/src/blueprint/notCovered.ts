// WEB-062: what the plan does not cover for the owner's kind of business, as the demo host sends it beside the draft and the review.
import type { Loc } from './types';

export type NotCovered =
  | { kind: 'listed'; note: Loc; needs: ReadonlyArray<{ ref: string; label: Loc; request: string }>; mayNotNeed: ReadonlyArray<Loc> }
  | { kind: 'person'; words?: string } // something else: a person looks at it
  | { kind: 'unknown' };

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);
const loc = (v: unknown): v is Loc => isObject(v) && typeof v.en === 'string' && typeof v.ar === 'string';
const need = (v: unknown) => isObject(v) && typeof v.ref === 'string' && loc(v.label) && typeof v.request === 'string';

/** Null when the plan is built for this kind of business. 'bad' for anything unexpected: a missing part is never left unsaid. */
export function parseNotCovered(body: unknown): NotCovered | null | 'bad' {
  const v = isObject(body) ? body.notCovered : undefined;
  if (v === null) return null;
  if (!isObject(v)) return 'bad';
  if (v.kind === 'unknown') return { kind: 'unknown' };
  if (v.kind === 'person' && (v.words === undefined || typeof v.words === 'string')) return { kind: 'person', words: v.words };
  const listed = v.kind === 'listed' && loc(v.note) && Array.isArray(v.needs) && v.needs.every(need) && Array.isArray(v.mayNotNeed) && v.mayNotNeed.every(loc);
  return listed ? (v as NotCovered) : 'bad';
}

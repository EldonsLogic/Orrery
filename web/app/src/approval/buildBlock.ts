// WEB-052: the build-state refusal shown on the owner approval screen (BPL-074, BS-018). The adapter's answer is
// untrusted: parse it fail-closed so the screen never prints a broken sentence or an unbounded list.
import type { ReviewModel } from './types';

export const MAX_BUILD_BLOCK_ITEMS = 200;      // the build state names at most 200 (BPL-074); more means the list was cut
export const KNOWN_BUILD_BLOCK_CODES: ReadonlyArray<string> = ['BS-018'];
/** The identifier shape the build state accepts (`kind:ref`, at most 80 characters): a nonempty kind and a nonempty ref; anything else (`vat:`, `:x`, no colon) is never shown as an item. */
export const BUILD_BLOCK_ID = /^(?=.{3,80}$)[A-Za-z0-9_.-]+:[A-Za-z0-9_.:-]+$/;

type BuildBlock = NonNullable<ReviewModel['buildBlock']>;

/**
 * `undefined` when there is no block. Anything malformed becomes the code with no items (the generic sentence).
 * `partial` is kept when the adapter says the list is incomplete, and set here when ids were dropped or the list was unreadable,
 * so the owner is always pointed to the gaps section when the named items are not everything.
 */
export function parseBuildBlock(raw: unknown): BuildBlock | undefined {
  if (raw === undefined || raw === null) return undefined;
  const o = typeof raw === 'object' ? (raw as { code?: unknown; items?: unknown; partial?: unknown }) : {};
  const code = typeof o.code === 'string' ? o.code : 'BS-018';
  const readable = Array.isArray(o.items) && o.items.length <= MAX_BUILD_BLOCK_ITEMS && o.items.every((i) => typeof i === 'string');
  const all = readable ? Array.from(new Set(o.items as string[])) : [];
  const items = all.filter((i) => BUILD_BLOCK_ID.test(i));
  const partial = o.partial === true || !readable || items.length !== all.length;
  return partial ? { code, items, partial: true } : { code, items };
}

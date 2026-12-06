// WEB-052: the build-state refusal shown on the owner approval screen (BPL-074, BS-018). The adapter's answer is
// untrusted: parse it fail-closed so the screen never prints a broken sentence or an unbounded list.
import type { ReviewModel } from './types';

export const MAX_BUILD_BLOCK_ITEMS = 200;      // the build state refuses a longer list (BPL-074)
export const KNOWN_BUILD_BLOCK_CODES: ReadonlyArray<string> = ['BS-018'];

type BuildBlock = NonNullable<ReviewModel['buildBlock']>;

/** `undefined` when there is no block. Anything malformed becomes the code with no items (the generic sentence). */
export function parseBuildBlock(raw: unknown): BuildBlock | undefined {
  if (raw === undefined || raw === null) return undefined;
  const o = typeof raw === 'object' ? (raw as { code?: unknown; items?: unknown }) : {};
  const code = typeof o.code === 'string' ? o.code : 'BS-018';
  const ok = Array.isArray(o.items) && o.items.length <= MAX_BUILD_BLOCK_ITEMS && o.items.every((i) => typeof i === 'string');
  return { code, items: ok ? Array.from(new Set(o.items as string[])) : [] };
}

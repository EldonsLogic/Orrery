// Neighbours across the industry pages and, separately, across the role pages (the accountants page stands alone).
import { PAGES, type SitePage } from './pages';

export type SolutionSet = 'industry' | 'role';
const inSet = (set: SolutionSet) => PAGES.filter((p) => p.group === 'solution' && p.menu?.column === set);

/** Which set a solution page belongs to, if any. */
export const solutionSetOf = (page: SitePage): SolutionSet | undefined =>
  (['industry', 'role'] as const).find((s) => inSet(s).some((p) => p.id === page.id));

/** Previous and next page in the same set, wrapping at the ends. */
export function neighbours(page: SitePage): { prev: SitePage; next: SitePage } | undefined {
  const set = solutionSetOf(page);
  if (!set) return undefined;
  const list = inSet(set);
  const i = list.findIndex((p) => p.id === page.id);
  return { prev: list[(i - 1 + list.length) % list.length], next: list[(i + 1) % list.length] };
}

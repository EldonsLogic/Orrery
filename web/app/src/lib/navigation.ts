// Role-aware navigation view-model (WEB-003). Pure: Blueprint data and the caller in, items out.
// Deny by default through the same check the record screens use: an entity appears only when its
// list tool exists in the generated set and one of the caller's roles may call it.
import { pick } from '../records/labels';
import { toolFor, usable } from '../records/access';
import type { Caller, RecordsData } from '../records/types';
import type { DepartmentHome } from '../departments/types';
import type { ReportDefinition } from '../reports/types';

/** `under`: path prefix that marks the item as current, when it covers more than its own href. */
export type NavItem = { id: string; label: string; href: string; under?: string };
export type NavSection = { id: 'workspace' | 'records'; items: ReadonlyArray<NavItem> };

export function buildNav(data: RecordsData, caller: Caller, locale: string, labels: { home: string }): NavSection[] {
  const records = data.entities
    .filter((e) => usable(toolFor(data.tools, e.id, 'list'), caller))
    .map((e) => ({ id: e.id, label: pick(e.pluralLabels, locale, e.id), href: `/records/${e.id}/` }));
  const sections: NavSection[] = [{ id: 'workspace', items: [{ id: 'home', label: labels.home, href: '/home/' }] }];
  if (records.length > 0) sections.push({ id: 'records', items: records });
  return sections;
}

/**
 * Links to the department home screens (WEB-025) and the reports screen (WEB-006). Deny by default: each appears only
 * when one of the caller's roles may see something there. There is no department index, so that link opens the first
 * department the caller may see; the page's own tabs reach the others.
 */
export function screenLinks(
  departments: ReadonlyArray<Pick<DepartmentHome, 'id' | 'visibleToRoles'>>,
  reports: ReadonlyArray<Pick<ReportDefinition, 'visibleToRoles'>>,
  caller: Caller,
  labels: { departments: string; reports: string },
): NavItem[] {
  const sees = (x: { visibleToRoles: ReadonlyArray<string> }) => x.visibleToRoles.some((r) => caller.roleIds.includes(r));
  const first = departments.find(sees);
  const items: NavItem[] = [];
  if (first) items.push({ id: 'departments', label: labels.departments, href: `/departments/${first.id}/`, under: '/departments/' });
  if (reports.some(sees)) items.push({ id: 'reports', label: labels.reports, href: '/reports/' });
  return items;
}

export const isCurrent = (item: NavItem, pathname: string) => pathname.startsWith(item.under ?? item.href);

// WEB-062: the online judge demo's pages, from web/app/demo-pages.json, the one list of what it serves. A path is the
// start of an address in whole segments, and the closest one counts; `group` says whose data the page shows; `ready` false is a page not built yet.
import list from '../../demo-pages.json';

export const DEMO_GROUPS = ['plan', 'practice', 'more', 'team'] as const;
export type DemoGroup = (typeof DEMO_GROUPS)[number];
export type DemoPage = { path: string; group: DemoGroup | null; ready: boolean };

export const DEMO_PAGES = list as ReadonlyArray<DemoPage>;

/** The pages that say themselves that their data is made up and stays here (`*`: any one part of an address). onceSaid.test.tsx opens every page and compares. */
export const SAYS_ITSELF: ReadonlyArray<string> = [
  'practice', 'home', 'reports', 'departments/*', 'records', 'ask', 'search',
  'documents', 'files', 'inbox', 'connections', 'crm', 'crm/leads', 'marketing', 'marketing/consent', 'marketing/segments', 'marketing/email', 'marketing/email/*',
  'projects', 'manufacturing', 'manufacturing/boms', 'manufacturing/boms/*', 'manufacturing/work-orders/*', 'payroll', 'payroll/exports/*', 'payroll/runs/*', 'payroll/runs/*/payslips/*', 'settings/users',
  'console/components', 'console/packs', 'console/controls',
];

export const saysItself = (address: string): boolean => {
  const at = address.split('/').filter(Boolean);
  return SAYS_ITSELF.some((p) => {
    const parts = p.split('/');
    return parts.length === at.length && parts.every((part, i) => part === '*' || part === at[i]);
  });
};

export const demoPageOf = (address: string): DemoPage | undefined => {
  const at = `${address.split('/').filter(Boolean).join('/')}/`;
  return DEMO_PAGES.filter((p) => at.startsWith(`${p.path}/`)).sort((a, b) => b.path.length - a.path.length)[0];
};

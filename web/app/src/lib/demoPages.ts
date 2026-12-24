// WEB-062: the online judge demo's pages, from web/app/demo-pages.json, the one list of what it serves. A path is the
// start of an address in whole segments, and the closest one counts; `group` says whose data the page shows; `ready` false is a page not built yet.
import list from '../../demo-pages.json';

export const DEMO_GROUPS = ['plan', 'practice', 'more', 'team'] as const;
export type DemoGroup = (typeof DEMO_GROUPS)[number];
export type DemoPage = { path: string; group: DemoGroup | null; ready: boolean };

export const DEMO_PAGES = list as ReadonlyArray<DemoPage>;

export const demoPageOf = (address: string): DemoPage | undefined => {
  const at = `${address.split('/').filter(Boolean).join('/')}/`;
  return DEMO_PAGES.filter((p) => at.startsWith(`${p.path}/`)).sort((a, b) => b.path.length - a.path.length)[0];
};

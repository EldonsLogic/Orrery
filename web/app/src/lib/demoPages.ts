// WEB-062: the online judge demo's pages, from web/app/demo-pages.json, the one list of what it serves. A path is the
// start of an address in whole segments; `group` says whose data the page shows; `ready` false is a page not built yet.
import list from '../../demo-pages.json';

export const DEMO_GROUPS = ['plan', 'practice', 'more'] as const;
export type DemoGroup = (typeof DEMO_GROUPS)[number];
export type DemoPage = { path: string; group: DemoGroup | null; ready: boolean };

export const DEMO_PAGES = list as ReadonlyArray<DemoPage>;

export const demoPageOf = (address: string): DemoPage | undefined => {
  const at = `${address.split('/').filter(Boolean).join('/')}/`;
  return DEMO_PAGES.find((p) => at.startsWith(`${p.path}/`));
};

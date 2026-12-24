// The page map (docs/product/website-information-architecture.md). Menu, footer, sitemap, breadcrumbs and the
// catch-all route all read this list. Copy lives in messages: pages.<id>.title and pages.<id>.description.
import { STATUS_URL } from './config';
import type { IconName } from './icons';
import { liveLegalSlugs } from './legal-state';
import { GUIDE_SLUGS, TERM_SLUGS } from './resource-slugs';

export type PageGroup = 'product' | 'hub' | 'module' | 'solution' | 'country' | 'integration' | 'compare' | 'resource' | 'company' | 'legal';
export type MenuPanelId = 'product' | 'solutions' | 'countries' | 'resources';
export type MenuColumnId = 'platform' | 'finance' | 'operations' | 'people' | 'customers' | 'industry' | 'role' | 'accountants' | 'markets' | 'resources';
export type FooterColumnId = 'product' | 'modules' | 'solutions' | 'countries' | 'resources' | 'company';

export interface SitePage {
  /** Message key: pages.<id>. The path with slashes turned into hyphens. */
  id: string;
  /** Slug path without locale or slashes at the ends. English in both languages. */
  path: string;
  group: PageGroup;
  icon: IconName;
  /** Breadcrumb parent (a page id). Top-level pages have none. */
  parent?: string;
  menu?: { panel: MenuPanelId; column: MenuColumnId };
  footer?: FooterColumnId;
  /** Lives on another host: linked, never routed or put in the sitemap. */
  external?: string;
}

const idOf = (path: string) => path.replaceAll('/', '-');
type Extra = Pick<SitePage, 'parent' | 'menu' | 'footer' | 'external'>;
const page = (path: string, group: PageGroup, icon: IconName, extra: Extra = {}): SitePage => ({ id: idOf(path), path, group, icon, ...extra });

const modules: [string, IconName, MenuColumnId][] = [
  ['accounting', 'accounting', 'finance'], ['banking', 'banking', 'finance'], ['payments', 'payments', 'finance'],
  ['tax', 'tax', 'finance'], ['e-invoicing', 'invoice', 'finance'], ['reports', 'reports', 'finance'],
  ['sales', 'sales', 'operations'], ['purchasing', 'purchasing', 'operations'], ['inventory', 'inventory', 'operations'],
  ['manufacturing', 'manufacturing', 'operations'], ['pos', 'pos', 'operations'], ['storefront', 'storefront', 'operations'],
  ['hr', 'hr', 'people'], ['payroll', 'payroll', 'people'], ['projects', 'projects', 'people'],
  ['crm', 'crm', 'customers'], ['inbox', 'inbox', 'customers'], ['email-campaigns', 'email', 'customers'], ['marketing-automation', 'marketing', 'customers'],
];
const industries: [string, IconName][] = [
  ['trading-and-distribution', 'trading'], ['wholesale', 'wholesale'], ['retail', 'retail'], ['ecommerce', 'ecommerce'],
  ['contracting', 'contracting'], ['manufacturing', 'cog'], ['professional-services', 'services'],
];
const roles: [string, IconName][] = [
  ['owners', 'owner'], ['finance-teams', 'finance'], ['operations', 'operations'], ['hr-teams', 'team'], ['sales-teams', 'growth'],
];
const TOOLS: [string, IconName][] = [
  ['vat-calculator', 'tax'], ['end-of-service-calculator', 'payroll'], ['zakat-estimate', 'accounting'], ['e-invoicing-readiness', 'invoice'],
];
const countries = ['saudi-arabia', 'united-arab-emirates', 'egypt', 'qatar'];
const vendors = ['qoyod', 'wafeq', 'zoho-books', 'odoo', 'daftra'];
const legalIcons = { terms: 'terms', privacy: 'privacy', cookies: 'cookies', dpa: 'data', 'sub-processors': 'network', 'acceptable-use': 'rules' } as const;
// Only live legal pages are pages at all: a draft has no route, menu link or sitemap entry (see legal-state.ts).
const legal = liveLegalSlugs();

export const PAGES: readonly SitePage[] = [
  // Product
  page('platform', 'product', 'platform', { menu: { panel: 'product', column: 'platform' }, footer: 'product' }),
  page('how-it-works', 'product', 'workflow', { menu: { panel: 'product', column: 'platform' }, footer: 'product' }),
  page('sesh', 'product', 'assistant', { menu: { panel: 'product', column: 'platform' }, footer: 'product' }),
  page('pricing', 'product', 'pricing', { footer: 'product' }),
  page('trust', 'product', 'trust', { menu: { panel: 'product', column: 'platform' }, footer: 'product' }),
  // Hubs: landing pages and breadcrumb parents
  page('modules', 'hub', 'modules'),
  page('solutions', 'hub', 'solutions'),
  page('countries', 'hub', 'country'),
  // Modules
  ...modules.map(([slug, icon, column]) =>
    page(`modules/${slug}`, 'module', icon, { parent: 'modules', menu: { panel: 'product', column }, footer: 'modules' })),
  // Solutions
  ...industries.map(([slug, icon]) =>
    page(`solutions/${slug}`, 'solution', icon, { parent: 'solutions', menu: { panel: 'solutions', column: 'industry' }, footer: 'solutions' })),
  ...roles.map(([slug, icon]) =>
    page(`solutions/${slug}`, 'solution', icon, { parent: 'solutions', menu: { panel: 'solutions', column: 'role' }, footer: 'solutions' })),
  page('accountants', 'solution', 'partner', { menu: { panel: 'solutions', column: 'accountants' }, footer: 'solutions' }),
  // Countries
  ...countries.map((slug) =>
    page(`countries/${slug}`, 'country', 'country', { parent: 'countries', menu: { panel: 'countries', column: 'markets' }, footer: 'countries' })),
  // Integrations
  page('integrations', 'integration', 'integrations'),
  // Resources
  page('guides', 'resource', 'guides', { menu: { panel: 'resources', column: 'resources' }, footer: 'resources' }),
  page('glossary', 'resource', 'glossary', { menu: { panel: 'resources', column: 'resources' }, footer: 'resources' }),
  page('tools', 'resource', 'tools', { menu: { panel: 'resources', column: 'resources' }, footer: 'resources' }),
  page('compare', 'compare', 'compare', { menu: { panel: 'resources', column: 'resources' }, footer: 'resources' }),
  page('facts', 'resource', 'facts', { menu: { panel: 'resources', column: 'resources' }, footer: 'resources' }),
  page('changelog', 'resource', 'changelog', { menu: { panel: 'resources', column: 'resources' }, footer: 'resources' }),
  ...TOOLS.map(([slug, icon]) => page(`tools/${slug}`, 'resource', icon, { parent: 'tools' })),
  ...[...vendors, 'spreadsheets', 'traditional-erp'].map((slug) => page(`compare/${slug}`, 'compare', 'compare', { parent: 'compare' })),
  ...GUIDE_SLUGS.map((slug) => page(`guides/${slug}`, 'resource', 'guides', { parent: 'guides' })),
  ...TERM_SLUGS.map((slug) => page(`glossary/${slug}`, 'resource', 'glossary', { parent: 'glossary' })),
  // Company and legal
  page('about', 'company', 'about', { footer: 'company' }),
  page('contact', 'company', 'contact', { footer: 'company' }),
  page('help', 'company', 'help', { footer: 'company' }),
  page('partners', 'company', 'partner', { footer: 'company' }),
  page('press', 'company', 'press', { footer: 'company' }),
  ...(legal.length ? [page('legal', 'legal', 'terms', { footer: 'company' })] : []),
  ...legal.map((slug) => page(`legal/${slug}`, 'legal', legalIcons[slug], { parent: 'legal' })),
  page('status', 'company', 'status', { footer: 'company', external: STATUS_URL }),
];

export const pageById = (id: string): SitePage | undefined => PAGES.find((p) => p.id === id);
export const pageByPath = (path: string): SitePage | undefined => PAGES.find((p) => p.path === path && !p.external);
/** Pages that have a route on this site (everything except external links). */
export const ROUTED_PAGES = PAGES.filter((p) => !p.external);

// QA-014: the screens added to the axe run after the first set (axe.test.tsx runs them). Loaded states, then empty,
// denied, not found and failed states where a screen has them.
import { act, type ReactElement } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import ProjectsPage from '../app/(app)/projects/page';
import { CrmScreen } from '../components/crm/CrmScreens';
import { LeadList, Pipeline } from '../components/crm/CrmViews';
import { InboxScreen } from '../components/inbox/InboxScreens';
import { ConversationList } from '../components/inbox/InboxViews';
import { ProjectsScreen } from '../components/projects/ProjectsScreen';
import { projectsFixture } from '../components/projects/fixture';
import { ManufacturingScreen } from '../components/manufacturing/ManufacturingScreens';
import { BomList, WorkOrderList } from '../components/manufacturing/ManufacturingViews';
import { MarketingScreen } from '../components/marketing/MarketingScreens';
import { CampaignList, Consent, SegmentList } from '../components/marketing/MarketingViews';
import { EmailLibrary, EmailScreen } from '../components/email-builder/EmailScreens';
import { PayrollScreen } from '../components/payroll/PayrollScreens';
import { RunList } from '../components/payroll/PayrollViews';
import { BrandingScreen } from '../components/settings/branding/BrandingScreen';
import { SettingsLayout } from '../components/settings/SettingsLayout';
import { DocumentTemplatesScreen } from '../components/settings/documents/DocumentTemplatesScreen';
import { createFakeBrandingPort } from '../settings/branding/port';
import { createFakeDocumentTemplatesPort } from '../settings/documents/port';
import { OnboardingFlow } from '../components/onboarding/OnboardingFlow';
import { initialOnboarding, onboardingSteps } from '../lib/onboarding';
import { FactoryScreen } from '../components/factory/FactoryScreen';
import { fixturePort as factoryPort } from '../factory/port';
import { PackPublishScreen } from '../components/packpublish/PackPublishScreen';
import { fixturePort as packPort } from '../packpublish/port';
import { placeholderPort, type SupportGrantPort } from '../console/port';
import type { ConsoleProviderProps } from '../components/console/ConsoleProvider';
import { fixtureSession, type SessionState } from '../lib/session';
import { messages } from '../i18n';
import type { Screen } from './axe.test';

type Helpers = {
  plain: (name: string, shows: string, node: ReactElement, extra?: Partial<Screen>) => Screen;
  staff: (name: string, shows: string, node: ReactElement, props?: Partial<ConsoleProviderProps>, steps?: () => Promise<void>) => Screen;
  click: (selector: string) => Promise<void>;
  fill: (selector: string, value: string) => Promise<void>;
  find: <T extends Element = HTMLElement>(selector: string) => T;
};

export function moreScreens({ plain, staff, click, fill }: Helpers): (Screen & { strict: true })[] {
  const ready = fixtureSession as Extract<SessionState, { status: 'ready' }>;
  const nobody: SessionState = { ...ready, claims: { ...ready.claims, roles: [] } };
  /** Clicks the n-th element matching the selector. */
  const nth = (selector: string, n: number) => () => act(async () => {
    const el = document.querySelectorAll<HTMLElement>(selector)[n]!;
    el.focus();
    el.click();
  });
  /** The same screen, also holding where keyboard focus is after the steps. */
  const holds = (focused: string, screen: Screen): Screen => ({ ...screen, name: `${screen.name} focus`, focused });
  const confirmStep = '[data-testid="confirm"], [data-testid="step-up"]';
  const inOrder = (...steps: (() => Promise<void>)[]) => async () => {
    for (const s of steps) await s();
  };
  const denied = (name: string, node: ReactElement) => plain(`${name} denied`, 'h1 ~ [role="status"], h1 ~ [role="alert"], header ~ [role="status"], header ~ [role="alert"]', node, { session: nobody });
  const alert = '[role="status"], [role="alert"]';
  const crm = (name: string, shows: string, view: Parameters<typeof CrmScreen>[0]) => plain(`crm ${name}`, shows, <CrmScreen {...view} />);
  const mfg = (name: string, shows: string, view: Parameters<typeof ManufacturingScreen>[0]) => plain(`manufacturing ${name}`, shows, <ManufacturingScreen {...view} />);
  const mkt = (name: string, shows: string, view: Parameters<typeof MarketingScreen>[0]) => plain(`marketing ${name}`, shows, <MarketingScreen {...view} />);
  const pay = (name: string, shows: string, view: Parameters<typeof PayrollScreen>[0], steps?: () => Promise<void>) => plain(`payroll ${name}`, shows, <PayrollScreen {...view} />, { steps });
  const projects = (name: string, shows: string, steps?: () => Promise<void>) => plain(`projects ${name}`, shows, <ProjectsPage />, { steps });
  const NoTasks = () => {
    const t = useTranslations('projects');
    return <ProjectsScreen t={t} locale={useLocale() as 'ar' | 'en'} data={{ ...projectsFixture, tasks: [] }} views={projectsFixture.views} />;
  };
  const email = (name: string, shows: string, steps?: () => Promise<void>, id = 'monthly_offer') => plain(`email ${name}`, shows, <EmailScreen id={id} />, { steps });
  const emailStep = nth('header [role="group"] button', 1);
  const block = (id: string) => () => click(`li[data-row="${id}"] button[data-control="name"]`);
  /** The Arabic variant carries the block types the English one leaves out. */
  const arabicBlock = (id: string) => inOrder(() => click('header button[lang="ar"]'), block(id));
  const branding = (name: string, shows: string, port = createFakeBrandingPort(), steps?: () => Promise<void>) =>
    plain(`settings branding ${name}`, shows, <SettingsLayout active="branding"><BrandingScreen portFor={() => port} /></SettingsLayout>, { steps });
  const documents = (name: string, shows: string, port = createFakeDocumentTemplatesPort(), steps?: () => Promise<void>) =>
    plain(`settings documents ${name}`, shows, <DocumentTemplatesScreen portFor={() => port} />, { steps });
  const broken = async () => Promise.reject(new Error('down'));
  const waiting: SupportGrantPort = { ...placeholderPort, auditView: () => new Promise<void>(() => {}) };
  const rejecting: SupportGrantPort = { ...placeholderPort, auditView: broken };
  const requests = (name: string, shows: string, node: ReactElement, props: Partial<ConsoleProviderProps> = {}, steps?: () => Promise<void>) => staff(name, shows, node, props, steps);
  const request = 'main section ul button';
  const pack = (n: number) => nth('main section ul button', n);

  const screens: Screen[] = [
    crm('pipeline', 'section[data-stage] li a', { view: 'pipeline' }),
    crm('leads', 'table tbody tr a', { view: 'leads' }),
    crm('lead', '#crm-activities ~ ul', { view: 'lead', id: 'lead-1' }),
    crm('lead without activity', '#crm-activities ~ p', { view: 'lead', id: 'lead-2' }),
    crm('opportunity', 'dl dd', { view: 'opportunity', id: 'opp-6' }),
    crm('not found', alert, { view: 'lead', id: 'nope' }),
    plain('crm pipeline empty', 'h1', <Pipeline allowed rows={[]} />, { says: (l) => messages[l].crm.pipeline.empty }),
    plain('crm leads empty', 'table td[colspan]', <LeadList allowed rows={[]} />),
    denied('crm', <CrmScreen view="pipeline" />),

    plain('inbox list', 'ul li a', <InboxScreen />),
    plain('inbox no match', 'input[type="search"]', <InboxScreen />, { steps: () => fill('input[type="search"]', 'zzzz'), says: (l) => messages[l].inbox.noMatch }),
    plain('inbox empty', 'input[type="search"]', <ConversationList allowed rows={[]} />, { says: (l) => messages[l].inbox.empty }),
    plain('inbox thread', 'ol li', <InboxScreen id="conv_0001" />),
    plain('inbox instagram thread', 'ol li', <InboxScreen id="conv_0060" />),
    plain('inbox blocked thread', 'ol li', <InboxScreen id="conv_0003" />),
    plain('inbox not found', alert, <InboxScreen id="nope" />),
    denied('inbox', <InboxScreen />),

    projects('board', '[role="group"] button[aria-pressed="true"]'),
    projects('timeline', 'table tbody tr', nth('[role="group"] button[aria-pressed]', 1)),
    projects('calendar', '[role="region"] table td li', nth('[role="group"] button[aria-pressed]', 2)),
    plain('projects empty', '[role="group"] + p', <NoTasks />),
    denied('projects', <ProjectsPage />),

    mfg('work orders', 'table tbody tr a', { view: 'workOrders' }),
    mfg('work order', 'table tbody tr', { view: 'workOrder', id: 'wo-1' }),
    mfg('work order without lines', 'table td[colspan]', { view: 'workOrder', id: 'wo-4' }),
    mfg('boms', 'table tbody tr a', { view: 'boms' }),
    mfg('bom', 'table tbody tr', { view: 'bom', id: 'bom-table' }),
    mfg('not found', alert, { view: 'bom', id: 'nope' }),
    plain('manufacturing work orders empty', 'table td[colspan]', <WorkOrderList allowed rows={[]} />),
    plain('manufacturing boms empty', 'table td[colspan]', <BomList allowed rows={[]} />),
    denied('manufacturing', <ManufacturingScreen view="workOrders" />),

    mkt('campaigns', 'table tbody tr a', { view: 'campaigns' }),
    mkt('campaign', '#marketing-email', { view: 'campaign', id: 'cmp-1' }),
    mkt('campaign without messages', 'h1 bdi', { view: 'campaign', id: 'cmp-4' }),
    mkt('segments', 'h2[id^="segment-"]', { view: 'segments' }),
    mkt('consent', 'table tbody tr', { view: 'consent' }),
    mkt('not found', alert, { view: 'campaign', id: 'nope' }),
    plain('marketing campaigns empty', 'table td[colspan]', <CampaignList allowed rows={[]} />),
    plain('marketing segments empty', 'nav ~ p', <SegmentList allowed rows={[]} />),
    plain('marketing consent empty', 'table td[colspan]', <Consent allowed records={[]} />),
    denied('marketing', <MarketingScreen view="consent" />),

    plain('email library', 'ul li a', <EmailScreen />),
    plain('email library empty', 'header + p', <EmailLibrary allowed rows={[]} />),
    email('builder', 'aside ol li'),
    email('text block', 'textarea', block('body')),
    email('product block', 'li[data-row="featured"] button[aria-pressed="true"]', block('featured')),
    email('button block', 'li[data-row="cta"] button[aria-pressed="true"]', block('cta')),
    email('divider block', 'li[data-row="rule"] button[aria-pressed="true"]', arabicBlock('rule')),
    email('saved block', 'li[data-row="header"] button[aria-pressed="true"]', arabicBlock('header')),
    email('image block', 'li[data-row="hero"] button[aria-pressed="true"]', block('hero'), 'welcome'),
    email('send', '#send-title', emailStep),
    email('send requested', '#send-title ~ [role="status"]', inOrder(emailStep, () => fill('#send-title ~ div select', 'contacts_with_mobile'),
      () => fill('input[type="date"]', '2099-01-04'), () => fill('input[type="time"]', '11:00'), nth('#send-title ~ button', 0))),
    email('not found', alert, undefined, 'nope'),
    denied('email', <EmailScreen />),

    pay('runs', 'table tbody tr a', { view: 'runs' }),
    pay('run', 'table tbody tr', { view: 'run', id: 'qa-2026-12' }),
    { ...pay('run approve step', 'section button', { view: 'run', id: 'qa-2026-12' }, nth('section button:not(:disabled)', 0)), says: (l) => messages[l].payroll.approval.confirmApprove },
    pay('run send back step', 'section input', { view: 'run', id: 'qa-2026-12' }, nth('section button:not(:disabled)', 1)),
    pay('payslip', 'article dl', { view: 'payslip', id: 'qa-2026-12', employeeId: 'e1' }),
    { ...pay('payslip other language', 'article[lang]', { view: 'payslip', id: 'qa-2026-12', employeeId: 'e1' },
      async () => click(`button[lang="${document.documentElement.lang === 'ar' ? 'en' : 'ar'}"]`)), bilingual: true },
    pay('exports', 'ul li h2', { view: 'exports' }),
    pay('qatar wps', 'table tbody tr', { view: 'qatarWps' }),
    pay('egypt forms', '#eg-tax', { view: 'egyptForms' }),
    pay('saudi mudad', 'table tbody tr', { view: 'saudiMudad' }),
    pay('uae wps', 'table tbody tr', { view: 'uaeWps' }),
    pay('not found', alert, { view: 'run', id: 'nope' }),
    plain('payroll runs empty', 'table td[colspan]', <RunList access={{ view: true, salaries: true, approve: true }} rows={[]} />),
    denied('payroll', <PayrollScreen view="runs" />),

    branding('loaded', 'input[type="color"]:not(:disabled)'),
    branding('colour refused', '#branding-failed, input[aria-invalid="true"]', undefined, () => fill('input[pattern]', 'FFFFFF')),
    branding('load failed', alert, { ...createFakeBrandingPort(), load: broken }),
    denied('settings branding', <BrandingScreen />),
    documents('loaded', '#documents-buyer-vat'),
    documents('buyer check failed', '#documents-buyer-vat ~ [role="alert"]', undefined,
      inOrder(() => fill('section[aria-labelledby="documents-buyer-vat"] select', 'missing'), nth('section[aria-labelledby="documents-buyer-vat"] button', 0))),
    documents('load failed', alert, { ...createFakeDocumentTemplatesPort(), load: broken }),
    plain('settings documents read only', '#documents-buyer-vat', <DocumentTemplatesScreen />, { session: nobody, says: (l) => messages[l].documents.readOnly.title }),
    documents('changed by somebody else', '[aria-live="polite"] [role="alert"]', { ...createFakeDocumentTemplatesPort(), save: async () => ({ ok: false, code: 'conflict' }) },
      nth('section[aria-labelledby="documents-title"] button', 4)), // three templates, the buyer check, save

    ...onboardingSteps.map((id, index) => plain(`onboarding ${id}`, `li[data-step="${id}"][aria-current="step"]`, <OnboardingFlow initial={{ ...initialOnboarding, index }} />)),
    // The used button goes away on the last step (Next becomes a link) and on the first (Back).
    holds('h1', plain('onboarding last step reached', 'li[data-step]:last-child[aria-current="step"]', <OnboardingFlow initial={{ ...initialOnboarding, index: onboardingSteps.length - 2 }} />,
      { steps: nth('h1 ~ div button', 1) })),
    holds('h1', plain('onboarding back to start', 'li[data-step]:first-child[aria-current="step"]', <OnboardingFlow initial={{ ...initialOnboarding, index: 1 }} />,
      { steps: nth('h1 ~ div button', 0) })),

    requests('requests', request, <FactoryScreen />),
    ...[0, 1, 2].map((n) => requests(`request detail ${n + 1}`, 'main article h2', <FactoryScreen />, {}, nth(request, n))),
    requests('requests empty', 'main section [role="status"]', <FactoryScreen port={{ ...factoryPort, list: async () => ({ ok: true, minTenants: 2, requests: [] }) }} />),
    requests('requests failed', 'main section [role="alert"]', <FactoryScreen port={{ ...factoryPort, list: broken }} />),
    requests('requests denied', 'main [role="alert"]', <FactoryScreen />, { claims: null }),
    requests('requests audit pending', 'main [role="status"]', <FactoryScreen />, { port: waiting }),
    requests('requests audit failed', 'main [role="alert"]', <FactoryScreen />, { port: rejecting }),
    requests('packs', request, <PackPublishScreen />),
    ...[0, 1, 2, 3].map((n) => requests(`pack detail ${n + 1}`, 'main table tbody tr', <PackPublishScreen />, {}, pack(n))),
    requests('pack confirm step', '[data-testid="confirm"]', <PackPublishScreen />, {}, inOrder(pack(0), nth('main li[data-done="false"] button:not(:disabled)', 0))),
    ...[
      { name: 'request', node: <FactoryScreen />, open: request, trigger: 'main section[aria-labelledby^="act-"] button:not(:disabled)' },
      { name: 'pack', node: <PackPublishScreen />, open: request, trigger: 'main li[data-done="false"] button:not(:disabled)' },
    ].flatMap(({ name, node, open, trigger }) => {
      const asked = inOrder(nth(open, 0), nth(trigger, 0));
      return [
        holds('[role="dialog"][data-testid]', requests(`${name} confirm`, confirmStep, node, {}, asked)),
        holds(trigger, requests(`${name} confirm cancelled`, trigger, node, {}, inOrder(asked, nth('[data-testid] button', 1)))),
      ];
    }),
    requests('pack confirm step with a code', '[data-testid="confirm"] input', <PackPublishScreen port={{ ...packPort, live: true }} />, {}, inOrder(pack(0), nth('main li[data-done="false"] button:not(:disabled)', 0))),
    requests('packs empty', 'main section [role="status"]', <PackPublishScreen port={{ ...packPort, list: async () => ({ ok: true, me: { staffId: 's' }, drafts: [] }) }} />),
    requests('packs failed', 'main section [role="alert"]', <PackPublishScreen port={{ ...packPort, list: async () => ({ ok: false, code: 'unavailable' }) }} />),
  ];
  return screens.map((s) => ({ ...s, strict: true }));
}

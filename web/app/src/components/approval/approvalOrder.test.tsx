// @vitest-environment jsdom
// WEB-062: what is approved comes first, the decision next, and the whole plan stays below it, in full and in reach.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../../i18n';
import { fakePort, fixtureReview } from '../../approval/fixture';
import type { ApprovalPort, CostSection, DecisionResult, GapsSection, ReviewModel, SummaryItem, SummarySection } from '../../approval/types';
import type { Origins } from '../../blueprint/origins';
import { OwnerApprovalView } from './OwnerApprovalView';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let host: HTMLElement;
afterEach(() => { act(() => root?.unmount()); host.remove(); root = null; });

type Extra = { origins?: Origins | null; coverageNote?: string; approved?: React.ReactNode; port?: ApprovalPort };
function mount(view: ReviewModel, locale: 'ar' | 'en' = 'en', { port = fakePort(), ...extra }: Extra = {}) {
  host = document.body.appendChild(document.createElement('div'));
  root = createRoot(host);
  const render = (v: ReviewModel) =>
    act(() => root!.render(
      <NextIntlClientProvider locale={locale} messages={messages[locale]}>
        <OwnerApprovalView view={v} port={port} {...extra} />
      </NextIntlClientProvider>,
    ));
  render(view);
  return render;
}
const T = messages.en.ownerApproval;
const LOCALES = ['en', 'ar'] as const;
const click = (el: Element) => act(async () => (el as HTMLElement).click());
const button = (label: string) => [...host.querySelectorAll('button')].find((b) => b.textContent!.includes(label))!;
const before = (a: Element, b: Element) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
const at = (id: string) => host.querySelector(`#${id}`)!;

const loc = (en: string, ar = en) => ({ en, ar, cut: false });
const item = (kind: string, id: string, name: string, details?: object) => ({ kind, kindKey: `oa.kind.${kind}`, id, labels: loc(name), details, untrustedText: true }) as SummaryItem;
const base = fixtureReview.sections.find((s) => s.id === 'summary') as SummarySection;
const role = { admin: false, chatActions: true, permissions: [{ entity: 'customer', actions: ['read', 'export'] }], scope: { type: 'company', values: [] } };
const rule = { entity: 'customer', action: 'submit', selfApproval: false, conditional: false, conditions: [], steps: [{ order: 1, approverRole: 'owner', mode: 'any_one', timeoutHours: 48, escalateToRole: null }] };
const items = [item('entity', 'customer', 'Customer'), item('entity', 'supplier', 'Supplier'), item('role', 'owner', 'Owner', role), item('approval', 'big', 'Large orders', rule)];
const withSections = (over: { items?: SummaryItem[]; gaps?: Partial<GapsSection> }): ReviewModel => ({
  ...fixtureReview,
  sections: fixtureReview.sections.map((s) => (s.id === 'summary' && over.items ? { ...base, counts: { entity: 2, role: 1, approval: 1 }, items: over.items } : s.id === 'gaps' ? { ...s, ...over.gaps } : s)) as ReviewModel['sections'],
});
const plan = withSections({ items, gaps: { blocksProductionKey: 'oa.gaps.blocks_production' } });
const approvedPlan: ReviewModel = { ...plan, canDecide: false, state: { value: 'approved', labelKey: 'oa.state.approved' }, buildStateKey: 'oa.build.owner_approved',
  decisions: plan.decisions.map((d) => ({ ...d, allowed: false })), blockers: [{ key: 'already_decided', labelKey: 'oa.blocker.already_decided' }] };
const origins: Origins = { canCorrect: true, rows: [
  { id: 'q_country', status: 'said', value: { en: 'Egypt', ar: 'مصر' } }, { id: 'q_currency', status: 'assumed', value: null }, { id: 'q_po_threshold', status: 'assumed', value: { en: '100,000', ar: '100,000' } },
] };

describe('the order of the approval page', () => {
  it.each(LOCALES)('summary, decision, then every part of the plan, each one linked from the summary (%s)', (l) => {
    mount(plan, l, { origins });
    const glance = at('oa-glance');
    expect(before(glance, at('oa-decide'))).toBe(true);
    for (const id of ['oa-origins', 'oa-cost', 'oa-gaps', 'oa-summary', 'oa-simulation']) {
      expect(before(at('oa-decide'), at(id)), id).toBe(true);
      expect(glance.parentElement!.querySelector(`a[href="#${id}"]`), id).toBeTruthy();
    }
    const toDecision = [...host.querySelectorAll('a[href="#oa-decide"]')];
    expect(before(toDecision[0]!, glance)).toBe(true); // one tap from the top
    expect(before(at('oa-summary'), toDecision.at(-1)!)).toBe(true); // and back from every part
    for (const a of host.querySelectorAll<HTMLAnchorElement>('a[href^="#"]')) expect(host.querySelector(a.getAttribute('href')!), a.outerHTML).toBeTruthy();
  });

  it.each(LOCALES)('the summary carries what the owner must know before deciding (%s)', (l) => {
    const m = messages[l].ownerApproval;
    mount(plan, l, { origins, coverageNote: m.live.examples });
    const text = at('oa-glance').parentElement!.textContent!;
    expect(text).toContain(l === 'ar' ? 'شركة العينة للتجارة' : 'Sample Trading Co');
    expect(text).toContain('SAR 2645.00');
    expect(text).toContain(m.cost.not_binding);
    expect(text).toContain(m.ui.gapCounts.replace('{covered}', '1').replace('{partial}', '1').replace('{uncovered}', '1'));
    expect(text).toContain(m.gaps.blocks_production_short);
    expect(text).toContain(m.live.examples);
    expect(text).toContain(m.glance.said.replace('{count}', '1'));
    expect(text).toContain(m.glance.assumed.replace('{count}', '2'));
    expect(text).toContain(messages[l].planOrigins.approving);
  });

  it('says in the summary, before the decision, when the list of where lines came from is missing', () => {
    mount(plan, 'en', { origins: null });
    expect(at('oa-glance').parentElement!.textContent).toContain(messages.en.planOrigins.unavailable);
  });

  it.each(LOCALES)('says what keeps the plan from going live beside what is not covered (%s)', (l) => {
    const m = messages[l].ownerApproval;
    mount(plan, l, { coverageNote: m.live.examples });
    const gaps = host.querySelector('section[aria-labelledby="oa-gaps"]')!;
    expect(gaps.textContent).toContain(m.gaps.blocks_production);
    expect(gaps.textContent).toContain(m.live.examples);
  });

  it.each([[plan, null], [plan, 'approve'], [approvedPlan, null]] as const)('headings never skip a level (%#)', async (view, choice) => {
    mount(view, 'en', { origins, approved: <h2>Next</h2> });
    if (choice) await click(button(T.decision[choice]));
    const levels = [...host.querySelectorAll('h1,h2,h3,h4')].map((h) => Number(h.tagName[1]));
    expect(levels[0]).toBe(1);
    levels.slice(1).forEach((n, i) => expect(n - levels[i]!, levels.join()).toBeLessThanOrEqual(1));
  });

  it('keeps the form in the page, never in a box that scrolls and hides Send', () => {
    const css = readFileSync(join(__dirname, 'Approval.module.css'), 'utf8');
    expect(css).not.toMatch(/overflow-y|max-block-size/);
  });
});

describe('the whole plan stays on the page', () => {
  const folds = () => [...host.querySelectorAll<HTMLDetailsElement>('li > details')]; // the items of the plan
  it.each(LOCALES)('names every item and groups them by kind with their count (%s)', (l) => {
    mount(plan, l);
    const groups = [...host.querySelectorAll('section[aria-labelledby="oa-summary"] h3')].map((h) => h.textContent);
    const k = messages[l].ownerApproval.kinds;
    expect(groups).toEqual([`${k.entity} 2`, `${k.role} 1`, `${k.approval} 1`]);
    for (const it of items) expect(host.textContent).toContain(it.labels.en);
  });
  it('folds what a job role may do, shows approval rules open, and drops nothing', () => {
    mount(plan);
    expect(folds().map((d) => [d.querySelector('summary')!.textContent, d.open])).toEqual([['Owner', false], ['Large orders', true]]);
    expect(folds()[0]!.textContent).toContain('Customer: see and export');
    expect(folds()[0]!.textContent).toContain(T.detail.admin);
  });
  it('shows a permission it does not know in full', () => {
    const odd = { ...role, permissions: [{ entity: 'customer', actions: ['read'], limit: 'own_branch' }, { entity: 'supplier' }] };
    mount(withSections({ items: [items[0]!, items[1]!, item('role', 'owner', 'Owner', odd)] }));
    expect(folds()[0]!.textContent).toContain('own_branch');
    expect(folds()[0]!.textContent).toContain('Supplier');
  });
  it('shows who approves first above who approves next, whatever the order of the list', () => {
    const [first, next] = [{ ...rule.steps[0]!, order: 1, approverRole: 'manager' }, { ...rule.steps[0]!, order: 2 }];
    mount(withSections({ items: [...items.slice(0, 3), item('role', 'manager', 'Sales manager', role), item('approval', 'big', 'Large orders', { ...rule, steps: [next, first] })] }));
    const text = folds().find((d) => d.querySelector('summary')!.textContent === 'Large orders')!.textContent!;
    expect(text).toContain('Sales manager');
    expect(text.indexOf('Sales manager')).toBeLessThan(text.indexOf('Owner'));
  });
  it('opens every fold when the owner picks Approve, so all of it is shown while the three ticks are given', async () => {
    mount(plan);
    await click(button(T.decision.reject));
    expect(folds()[0]!.open).toBe(false);
    await click(button(T.decision.approve));
    expect(folds().every((d) => d.open)).toBe(true);
    await click(button(T.decision.request_changes));
    expect(folds().every((d) => d.open)).toBe(true); // nothing closes while the owner is reading
  });
});

describe('picking a decision', () => {
  it.each([[2000, 1], [0, 0]])('brings the form into sight only when it opens out of it (top %i)', async (top, times) => {
    const scroll = vi.fn();
    HTMLElement.prototype.scrollIntoView = scroll;
    const box = vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({ top } as DOMRect);
    mount(plan);
    await click(button(T.decision.approve));
    expect(scroll).toHaveBeenCalledTimes(times);
    box.mockRestore();
  });
});

describe('approving', () => {
  const send = () => button(T.ui.submit.replace('{decision}', T.decision.approve));
  it('needs all three ticks before Send, each beside a link to the part it is about', async () => {
    const port = fakePort();
    mount(plan, 'en', { port });
    await click(button(T.decision.approve));
    const ticks = [...host.querySelectorAll<HTMLInputElement>('fieldset input[type="checkbox"]')];
    expect(ticks).toHaveLength(3);
    expect(ticks.every((c) => !c.checked && before(c, send()))).toBe(true);
    const links = [...host.querySelectorAll('fieldset a')].map((a) => a.getAttribute('href'));
    expect(links).toEqual(plan.confirmations.map((c) => ({ summary: '#oa-summary', quote: '#oa-cost', gaps: '#oa-gaps' })[c.key]));
    for (const c of ticks) {
      expect(send().disabled).toBe(true);
      await click(c);
    }
    expect(send().disabled).toBe(false);
    await click(send());
    expect(port.calls).toHaveLength(1);
    expect(port.calls[0]!.confirmations).toEqual(plan.confirmations.map((c) => c.key));
  });

  it.each(LOCALES)('moves focus to the result once, and says it once (%s)', async (l) => {
    const m = messages[l].ownerApproval;
    const render = mount(plan, l, { approved: <h2>Next</h2> });
    expect(document.activeElement).toBe(document.body); // nothing moves on its own
    await click(button(m.decision.approve));
    for (const c of host.querySelectorAll('fieldset input')) await click(c);
    await click(button(m.ui.submit.replace('{decision}', m.decision.approve)));
    expect(document.activeElement!.textContent).toBe(m.ui.done);
    expect(document.activeElement!.tagName).toBe('H2');
    render(approvedPlan); // the host's own answer arrives
    expect(document.activeElement).toBe(host.querySelector('h1'));
    expect(host.querySelector('h1')!.textContent).toBe(m.ui.approvedTitle);
    expect(host.textContent!.split(m.ui.approvedTitle)).toHaveLength(2);
    for (const live of host.querySelectorAll('[role="status"], [role="alert"], [aria-live]')) expect(live.textContent).not.toMatch(new RegExp(`${m.ui.done}|${m.state.approved}`));
  });

  it('sends the owner back to the decision when the plan changed meanwhile, with the reason once', async () => {
    mount(plan, 'en', { port: fakePort({ ok: false, code: 'OA-006' }) });
    await click(button(T.decision.approve));
    for (const c of host.querySelectorAll('fieldset input')) await click(c);
    await click(send());
    expect(document.activeElement).toBe(at('oa-decide'));
    expect(host.textContent!.split(T.error['OA-006'])).toHaveLength(2);
    expect(host.querySelector('fieldset')).toBeNull();
  });
});

describe('an approved plan', () => {
  it.each(LOCALES)('says it is approved, and asks for nothing (%s)', (l) => {
    const m = messages[l].ownerApproval;
    mount(approvedPlan, l, { origins, approved: <h2>Next</h2> });
    expect(host.querySelector('h1')!.textContent).toBe(m.ui.approvedTitle);
    for (const gone of [m.title, m.intro, m.gaps.blocks_production, m.step_up_notice, m.ui.blockers, m.ui.actions, m.ui.glance, messages[l].planOrigins.approving]) expect(host.textContent).not.toContain(gone);
    for (const kept of [m.notice.not_live, m.notice.not_order, m.build.owner_approved, m.gaps.blocks_production_short, m.ui.glanceApproved]) expect(host.textContent).toContain(kept);
    expect(host.querySelector('header')!.textContent!.split(m.build.owner_approved)).toHaveLength(2); // said once
    expect(host.querySelector('header')!.textContent).not.toContain(m.state.approved);
    expect(host.querySelectorAll('button, a[href="#oa-decide"]')).toHaveLength(0);
    expect(before([...host.querySelectorAll('h2')].find((h) => h.textContent === 'Next')!, at('oa-glance'))).toBe(true); // what to do next comes first
    expect(document.activeElement).toBe(document.body); // opening the page moves no focus
  });
  it('still offers what the host allows when there is nothing to do next (a second owner may reject)', () => {
    mount({ ...approvedPlan, blockers: [], decisions: plan.decisions.map((d) => ({ ...d, allowed: d.key === 'reject' })) });
    expect(host.querySelector('h1')!.textContent).toBe(T.ui.approvedTitle);
    expect(button(T.decision.reject).disabled).toBe(false);
    expect(host.textContent).toContain(T.step_up_notice);
  });
  it.each(LOCALES)('a second owner who may still reject it can, also where the page has a way on (%s)', async (l) => {
    const m = messages[l].ownerApproval;
    const port = fakePort();
    mount({ ...approvedPlan, blockers: [], decisions: plan.decisions.map((d) => ({ ...d, allowed: d.key !== 'approve' })) }, l, { port, approved: <h2>Next</h2> });
    expect(host.querySelector('h1')!.textContent).toBe(m.ui.approvedTitle);
    await click(button(m.decision.reject));
    const reason = host.querySelector('select')!;
    await act(async () => {
      reason.value = reason.options[1]!.value;
      reason.dispatchEvent(new Event('change', { bubbles: true }));
    });
    await click(button(m.ui.submit.replace('{decision}', m.decision.reject)));
    expect(port.calls.map((c) => c.decision)).toEqual(['reject']);
    expect(host.querySelector('h1')!.textContent).toBe(m.after.rejected);
  });
  it.each(LOCALES)('says why it cannot go live, once and above the way on (%s)', (l) => {
    const m = messages[l].ownerApproval;
    mount({ ...approvedPlan, buildBlock: { code: 'BS-018', items: ['vat:vat.sa'] } }, l, { approved: <h2>Next</h2> });
    expect(host.textContent!.split(m.buildBlock.title)).toHaveLength(2);
    const next = [...host.querySelectorAll('h2')].find((h) => h.textContent === 'Next')!;
    expect(before([...host.querySelectorAll('[role="status"]')].find((e) => e.textContent!.includes(m.buildBlock.title))!, next)).toBe(true);
  });
});

describe('what the owner knows before Send', () => {
  const glance = () => at('oa-glance').parentElement!.textContent!;
  const plain = (s: string) => s.replace(/[\u2068\u2069]/g, '');
  it.each(LOCALES)('the price summary names what has no price yet, and how long the price is valid (%s)', (l) => {
    const m = messages[l].ownerApproval.ui;
    const cost = plan.sections.find((s) => s.id === 'cost') as CostSection;
    const none = { ...cost, lines: { recurring: [], one_off: [] }, unpriced: [{ requirement: 'component:core.customer' }, { requirement: 'payroll:payroll.sa' }] };
    mount({ ...plan, sections: plan.sections.map((s) => (s.id === 'cost' ? none : s)) }, l);
    const kinds = messages[l].ownerApproval.gap.kind;
    for (const name of [`${kinds.component}: ${messages[l].ownerApproval.module.core.customer}`, kinds.payroll]) expect(plain(glance())).toContain(m.unpricedItem.replace('{ref}', name));
    expect(host.textContent).not.toMatch(/core\.customer|payroll\.sa/);
    const until = new Intl.DateTimeFormat(l, { year: 'numeric', month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'UTC', timeZoneName: 'short' }).format(new Date(cost.validUntil));
    expect(glance()).toContain(`${m.validUntil}: ${until}`);
  });

  it.each(LOCALES)('every notice on the page stands before Send (%s)', async (l) => {
    const m = messages[l].ownerApproval;
    const o = messages[l].planOrigins;
    mount(plan, l, { origins, coverageNote: m.live.examples });
    await click(button(m.decision.approve));
    const send = button(m.ui.submit.replace('{decision}', m.decision.approve));
    const above = [...host.querySelectorAll('p')].filter((p) => before(p, send)).map((p) => p.textContent).join(' ');
    // The whole notice on what the page leaves out is one of them. It may be folded, as long as it opens in place (approvalPhone.test.tsx).
    for (const notice of [m.summary.not_shown_notice, m.summary.not_shown.branding, m.cost.not_binding, m.gaps.blocks_production_short, m.live.examples, m.sim.notice,
      m.notice.not_live, m.notice.not_order, m.step_up_notice, o.approving, o.correct]) expect(above, notice).toContain(notice);
  });

  it.each(LOCALES)('one sentence each says what "assumed" means and what is missing to go live (%s)', (l) => {
    const m = messages[l].ownerApproval;
    const row = (ref: string, status = 'uncovered') => ({ kindKey: 'oa.gap.kind.platform', status, statusKey: `oa.gap.status.${status}`, ref });
    const gaps = { blocksProductionKey: 'oa.gaps.blocks_production', items: [row('platform.approvals'), row('platform.other'), row('platform.roles', 'partial')] };
    mount(withSections({ gaps }), l, { origins });
    expect(glance()).toContain(m.glance.assumedMeans);
    const needs = plain(glance()).split(m.glance.needs.split('{items}')[0]!)[1]!;
    expect(needs).toContain(m.gap.short.platform.approvals);
    expect(needs).toContain(m.gap.kind.platform); // no words for it: still counted, by its kind
    expect(needs).not.toContain('platform.');
    expect(needs).not.toContain(m.gap.short.platform.roles); // partly covered does not keep the plan back
    act(() => root?.unmount());
    host.remove();
    const legal = { ...row('vat.return', 'partial'), kindKey: 'oa.gap.kind.vat' };
    mount(withSections({ gaps: { ...gaps, items: [...gaps.items, legal] } }), l, { origins });
    expect(plain(glance())).toContain(m.gap.kind.vat); // a legal part does, even when partly covered
  });
  it('counts what does not fit in the sentence on what is missing, and leaves the sentences out where nothing is', () => {
    const items = Array.from({ length: 7 }, (_, i) => ({ kindKey: 'oa.gap.kind.report', status: 'uncovered', statusKey: 'oa.gap.status.uncovered', ref: `r${i}` }));
    mount(withSections({ gaps: { blocksProductionKey: 'oa.gaps.blocks_production', items, moreItems: 2 } }), 'en', { origins: { canCorrect: false, rows: origins.rows.slice(0, 1) } });
    expect(plain(glance())).toContain('Report, Report, Report, Report, and 5 more.');
    expect(glance()).not.toContain(T.glance.assumedMeans);
    expect(glance()).not.toContain(messages.en.planOrigins.correct);
    act(() => root?.unmount());
    host.remove();
    mount(withSections({ gaps: { blocksProductionKey: null } }));
    expect(glance()).not.toContain(T.glance.needs.split('{items}')[0]!);
  });

  // Every ref the gap report can carry (services/discovery/gap_analysis/analyse.py), as owner_approval sends it on.
  const SENT: ReadonlyArray<readonly [kind: string, ref: string]> = [
    ...['zatca_phase1', 'zatca_phase2', 'uae_e_invoicing', 'eg_e_invoice', 'unknown'].map((mode) => ['compliance', `einvoicing.${mode}`] as const),
    ...['vat', 'payroll', 'wps'].flatMap((k) => ['sa', 'ae', 'eg', 'qa', 'unmapped'].map((c) => [k, `${k}.${c}`] as const)),
    ['platform', 'platform.roles'], ['platform', 'platform.approvals'],
    ['integration', 'integration.bank_feed'], ['integration', 'integration.my-app'], ['integration', 'integration.unmapped.0'],
    ['component', 'core.crm'], ['component', 'core.not_in_our_words'], ['entity', 'sales_invoice'], ['workflow', 'order_to_cash'], ['report', 'aged_receivables'],
    ['business', 'business.needs'], // a kind of business we have no list for (PR 955)
  ];
  it.each(LOCALES)('no internal key is on the page for any part that is open (%s)', (l) => {
    const m = messages[l].ownerApproval;
    for (const status of ['uncovered', 'partial', 'not_analysed']) {
      for (const [kind, ref] of SENT) {
        const gaps = { blocksProductionKey: 'oa.gaps.blocks_production', items: [{ kindKey: `oa.gap.kind.${kind}`, status, statusKey: `oa.gap.status.${status}`, ref }] };
        const cost = { id: 'cost' as const, labelKey: 'oa.section.cost', plannedKey: 'oa.cost.planned' };
        const view = withSections({ gaps });
        mount({ ...view, sections: view.sections.map((s) => (s.id === 'cost' ? cost : s)) }, l);
        expect(host.querySelectorAll('section[aria-labelledby="oa-gaps"] li'), ref).toHaveLength(1); // never hidden
        expect(plain(glance()), ref).toContain(m.glance.needs.split('{items}')[0]); // and counted
        expect(/.{0,40}(_|[a-z]\.[a-z0-9]).{0,40}/i.exec(host.innerHTML.replace(/<[^>]*>/g, ' '))?.[0], `${status} ${ref}`).toBeUndefined();
        act(() => root?.unmount());
        host.remove();
      }
    }
    mount(plan, l); // for the shared clean-up
  });
  it.each(LOCALES)('the summary names the needs of a kind of business we have no list for (%s)', (l) => {
    const items = [{ kindKey: 'oa.gap.kind.business', status: 'not_analysed', statusKey: 'oa.gap.status.not_analysed', ref: 'business.needs' }];
    mount(withSections({ gaps: { blocksProductionKey: 'oa.gaps.blocks_production', items } }), l);
    const name = l === 'en' ? 'what this kind of business needs' : 'ما يحتاج إليه هذا النوع من النشاط';
    expect(plain(glance())).toContain(messages[l].ownerApproval.glance.needs.replace('{items}', name));
  });
  it.each(LOCALES)('a part with a name in the plan is called by it (%s)', (l) => {
    const m = messages[l].ownerApproval;
    const gap = (kind: string, ref: string) => ({ kindKey: `oa.gap.kind.${kind}`, status: 'uncovered', statusKey: 'oa.gap.status.uncovered', ref });
    mount(withSections({ items, gaps: { blocksProductionKey: 'oa.gaps.blocks_production', items: [gap('entity', 'customer')] } }), l);
    for (const at_ of [plain(glance()), plain(host.querySelector('section[aria-labelledby="oa-gaps"] li')!.textContent!)]) expect(at_).toContain(`${m.gap.kind.entity}: Customer`);
  });

  it.each(LOCALES)('the first tick names how many lines are assumed, and what is sent stays the same (%s)', async (l) => {
    const m = messages[l].ownerApproval;
    const port = fakePort();
    mount(plan, l, { origins, port });
    await click(button(m.decision.approve));
    const label = host.querySelectorAll('fieldset label')[plan.confirmations.findIndex((c) => c.key === 'summary')]!.textContent!;
    expect(label).toContain('2');
    expect(label).not.toBe(m.confirm.summary);
    for (const c of host.querySelectorAll('fieldset input')) await click(c);
    await click(button(m.ui.submit.replace('{decision}', m.decision.approve)));
    expect(port.calls[0]!.confirmations).toEqual(plan.confirmations.map((c) => c.key));
  });
  it('the tick stays as it is when nothing is assumed', async () => {
    mount(plan, 'en', { origins: { canCorrect: true, rows: origins.rows.slice(0, 1) } });
    await click(button(T.decision.approve));
    expect([...host.querySelectorAll('fieldset label')].map((x) => x.textContent)).toContain(T.confirm.summary);
  });

  it.each(LOCALES)('a tick and its link do not say the same thing, and each link still names its part (%s)', async (l) => {
    const m = messages[l].ownerApproval;
    mount(plan, l, { origins });
    await click(button(m.decision.approve));
    const links = [...host.querySelectorAll('fieldset a')];
    expect(new Set(links.map((a) => a.textContent)).size).toBe(3);
    for (const a of links) {
      expect(a.firstChild!.textContent).toBe(m.ui.toPart); // what is seen
      expect(Object.values(m.section).some((name) => a.textContent!.includes(name))).toBe(true); // what a screen reader adds
    }
  });
});

describe('links to a part', () => {
  it.each([['the list', origins], ['no list', null]] as const)('take the focus with them (%s)', async (_, list) => {
    mount(plan, 'en', { origins: list });
    await click(button(T.decision.approve));
    const links = [...host.querySelectorAll<HTMLAnchorElement>('a[href^="#"]')];
    expect(links.map((a) => a.getAttribute('href'))).toContain('#oa-origins');
    for (const a of links) {
      const target = host.querySelector<HTMLElement>(a.getAttribute('href')!)!;
      target.focus();
      expect(document.activeElement, a.outerHTML).toBe(target);
    }
  });
});

describe('after a rejection or a request for changes', () => {
  const deferred = () => {
    let answer: (r: DecisionResult) => void = () => {};
    const port: ApprovalPort = { decide: () => new Promise((r) => { answer = r; }) };
    return { port, answer: (r: DecisionResult) => act(async () => answer(r)) };
  };
  const choose = async (m: typeof T, key: 'reject' | 'request_changes') => {
    await click(button(m.decision[key]));
    const reason = host.querySelector('select')!;
    await act(async () => {
      reason.value = plan.decisions.find((d) => d.key === key)!.reasons[0]!.value;
      reason.dispatchEvent(new Event('change', { bubbles: true }));
    });
    await click(button(m.ui.submit.replace('{decision}', m.decision[key])));
  };
  const settled = (value: 'rejected' | 'changes_requested', mine = true): ReviewModel => ({ ...plan, canDecide: !mine, state: { value, labelKey: `oa.state.${value}` },
    decisions: plan.decisions.map((d) => ({ ...d, allowed: !mine && d.key !== 'approve' })),
    blockers: [value, ...(mine ? ['already_decided'] : [])].map((key) => ({ key, labelKey: `oa.blocker.${key}` })) });
  const CASES = LOCALES.flatMap((l) => ([['reject', 'rejected'], ['request_changes', 'changes_requested']] as const).map(([key, value]) => [l, key, value] as const));

  it.each(CASES)('the title and the card say so and what happens next (%s, %s)', async (l, key, value) => {
    const m = messages[l].ownerApproval;
    const d = deferred();
    const render = mount(plan, l, { origins, port: d.port });
    await choose(m as typeof T, key);
    expect(host.querySelector('h1')!.textContent).toBe(m.title); // nothing is claimed while it is on its way
    await d.answer({ ok: true });
    const check = () => {
      expect(host.querySelector('h1')!.textContent).toBe(m.after[value]);
      expect(host.querySelector('header')!.textContent).toContain(m.after.means);
      const card = host.querySelector('section[aria-labelledby="oa-decide"]')!;
      expect(card.querySelector('h2')!.textContent).toBe(m.after.title);
      for (const again of [m.ui.done, m.state[value]]) expect(host.textContent, again).not.toContain(again); // the title said it
      expect(card.textContent).toContain(m.after.nextChat);
      expect(card.querySelector('a')!.getAttribute('href')).toMatch(/^\/chat\/?$/);
      expect(before(card, at('oa-glance'))).toBe(true);
      expect(document.activeElement).toBe(host.querySelector('h1'));
      for (const gone of [m.title, m.intro, m.state.awaiting, m.ui.blockers, m.ui.glance, m.gaps.blocks_production, m.step_up_notice, messages[l].planOrigins.approving]) expect(host.textContent, gone).not.toContain(gone);
      expect(host.querySelectorAll('button, a[href="#oa-decide"]')).toHaveLength(0);
    };
    check(); // at once
    render(settled(value));
    check(); // and when the host's own answer arrives
  });

  it('says the same when the page is opened again, without moving the focus', () => {
    mount(settled('rejected'), 'en', { origins: { ...origins, canCorrect: false } });
    expect(host.querySelector('h1')!.textContent).toBe(T.after.rejected);
    expect(host.querySelector('header')!.textContent).toBe(`${T.after.rejected}${T.after.means}`); // no badge says anything else
    expect(at('oa-decide').textContent).toBe(T.after.title);
    expect(host.textContent).toContain(T.after.next);
    expect(host.textContent).not.toContain(T.after.nextChat); // this host takes no corrections in the chat
    expect(document.activeElement).toBe(document.body);
  });

  it('a second owner still gets what the host allows, and is not told that they asked for it', () => {
    mount(settled('changes_requested', false), 'en', { origins });
    expect(host.querySelector('h1')!.textContent).toBe(T.after.changes_requested);
    expect(host.textContent).not.toContain(T.state.changes_requested);
    expect(button(T.decision.reject).disabled).toBe(false);
    expect(button(T.decision.approve).disabled).toBe(true);
    expect(host.textContent).toContain(T.step_up_notice);
  });
});

describe('a plan another owner approved', () => {
  it.each(LOCALES)('is not called something this owner approved (%s)', (l) => {
    const m = messages[l].ownerApproval;
    mount({ ...approvedPlan, blockers: [] }, l, { approved: <h2>Next</h2> });
    expect(at('oa-glance').textContent).toBe(m.ui.glanceOther);
    expect(host.textContent).toContain(m.ui.approvedByOther);
    expect(host.textContent).not.toContain(m.build.owner_approved);
  });
});

describe('a send that fails', () => {
  const fail = async (code: string) => {
    mount(plan, 'en', { port: fakePort({ ok: false, code }) });
    await click(button(T.decision.approve));
    for (const c of host.querySelectorAll('fieldset input')) await click(c);
    const send = button(T.ui.submit.replace('{decision}', T.decision.approve));
    send.focus();
    return send;
  };
  it('puts the focus on the reason, beside Send, and keeps the ticks', async () => {
    const send = await fail('step_up_failed');
    await click(send);
    expect(document.activeElement!.textContent).toBe(T.error.step_up_failed);
    expect(before(document.activeElement!, send)).toBe(true);
    expect([...host.querySelectorAll<HTMLInputElement>('fieldset input')].every((c) => c.checked)).toBe(true);
    await click(send); // and again after a second failure
    expect(document.activeElement!.textContent).toBe(T.error.step_up_failed);
  });
  it('leaves the focus where the owner has put it meanwhile', async () => {
    const send = await fail('generic');
    host.querySelector('h1')!.focus();
    await click(send);
    expect(document.activeElement).toBe(host.querySelector('h1'));
  });
});

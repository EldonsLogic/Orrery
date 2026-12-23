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
import type { ApprovalPort, GapsSection, ReviewModel, SummaryItem, SummarySection } from '../../approval/types';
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
  const folds = () => [...host.querySelectorAll<HTMLDetailsElement>('details')];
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
    for (const kept of [m.notice.not_live, m.notice.not_order, m.state.approved, m.gaps.blocks_production_short, m.ui.glanceApproved]) expect(host.textContent).toContain(kept);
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
});

// @vitest-environment jsdom
// WEB-027 review fixes: client behaviour (review swap, pending lock) needs a DOM; the other tests render to strings.
import { afterEach, describe, expect, it } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../../i18n';
import { fixtureReview } from '../../approval/fixture';
import type { ApprovalPort, DecisionResult, ReviewModel, SummarySection } from '../../approval/types';
import { OwnerApprovalView } from './OwnerApprovalView';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let host: HTMLElement | null = null;
afterEach(() => { act(() => root?.unmount()); host?.remove(); root = null; host = null; });

function mount(view: ReviewModel, port: ApprovalPort, locale: 'ar' | 'en' = 'en') {
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  const render = (v: ReviewModel) =>
    act(() => root!.render(
      <NextIntlClientProvider locale={locale} messages={messages[locale]}>
        <OwnerApprovalView view={v} port={port} />
      </NextIntlClientProvider>,
    ));
  render(view);
  return { render, text: () => host!.textContent ?? '' };
}
const click = (el: Element) => act(() => { (el as HTMLElement).click(); });
const btn = (label: string) => [...host!.querySelectorAll('button')].find((b) => b.textContent?.includes(label)) as HTMLButtonElement;
const submit = () => {
  click(btn(T.decision.reject));
  const sel = host!.querySelector('select')!;
  act(() => {
    sel.value = 'other';
    sel.dispatchEvent(new Event('change', { bubbles: true }));
  });
  click(btn(T.ui.submit.replace('{decision}', T.decision.reject)));
};
const T = messages.en.ownerApproval;
const next: ReviewModel = { ...fixtureReview, quoteDigest: 'd'.repeat(64) };

function deferredPort() {
  let resolve: (r: DecisionResult) => void = () => {};
  const port: ApprovalPort = { decide: () => new Promise<DecisionResult>((r) => { resolve = r; }) };
  return { port, resolve: (r: DecisionResult) => act(async () => resolve(r)) };
}

describe('owner approval screen: review swap and pending lock', () => {
  it('drops the earlier review status when the review changes while the port answer is still pending', async () => {
    const d = deferredPort();
    const ui = mount(fixtureReview, d.port);
    submit();
    expect(btn(T.decision.reject).disabled).toBe(true); // the call really is pending
    ui.render(next); // new review while the call for the old one is deferred
    await d.resolve({ ok: true });
    expect(ui.text()).not.toContain(T.ui.done);
    expect(ui.text()).not.toContain(T.error['OA-006']);
    expect(btn(T.decision.approve).getAttribute('aria-pressed')).toBe('false');
  });
  it('drops a stale (OA-006) lock when the review changes', async () => {
    const d = deferredPort();
    const ui = mount(fixtureReview, d.port);
    submit();
    await d.resolve({ ok: false, code: 'OA-006' });
    expect(ui.text()).toContain(T.error['OA-006']);
    ui.render(next);
    expect(ui.text()).not.toContain(T.error['OA-006']);
    expect(btn(T.decision.approve).disabled).toBe(false);
  });
  it('has one main button: the chosen decision\'s form makes its send button the only one', () => {
    const ui = mount(fixtureReview, deferredPort().port);
    const main = () => [...host!.querySelectorAll('button')].filter((b) => b.className.includes('primary')).map((b) => b.textContent);
    expect(main()).toEqual([T.decision.approve]);
    for (const d of ['approve', 'request_changes', 'reject'] as const) {
      click(btn(T.decision[d]));
      expect(main()).toEqual([T.ui.submit.replace('{decision}', T.decision[d])]);
      click(btn(T.decision[d])); // pressing it again may or may not close the form; the next choice replaces it
    }
  });
  it('disables the decision controls while a submission is pending', async () => {
    const d = deferredPort();
    const ui = mount(fixtureReview, d.port);
    submit();
    for (const k of ['approve', 'request_changes', 'reject'] as const) expect(btn(T.decision[k]).disabled).toBe(true);
    expect(host!.querySelector('select')!.disabled).toBe(true);
    expect(host!.querySelector('input[type="text"], input:not([type])')!.hasAttribute('disabled')).toBe(true);
    await d.resolve({ ok: true });
    expect(ui.text()).toContain(T.ui.done);
  });
});

describe('owner approval screen: item ids and valid-until', () => {
  const twins = (): ReviewModel => ({
    ...fixtureReview,
    sections: fixtureReview.sections.map((s) => {
      if (s.id !== 'summary') return s;
      const sum = s as SummarySection;
      const a = sum.items[0];
      return { ...sum, items: [{ ...a, id: 'cust_alpha' }, { ...a, id: 'cust_beta' }] };
    }),
  });
  it('shows each item id next to its name, so two items with the same label can be told apart', () => {
    for (const l of ['ar', 'en'] as const) {
      const out = mount(twins(), { decide: async () => ({ ok: true }) }, l).text();
      expect(out).toContain('cust_alpha');
      expect(out).toContain('cust_beta');
      expect(out).toContain(messages[l].ownerApproval.ui.itemId);
      act(() => root?.unmount()); host?.remove();
    }
  });
  it('says the plan in plain words: names for modules, records, roles and tests, a limit with its currency, no code names', () => {
    const loc = (en: string, ar: string) => ({ en, ar, cut: false });
    const base = fixtureReview.sections.find((s) => s.id === 'summary') as SummarySection;
    const items = [
      { ...base.items[0], kind: 'entity', id: 'sales_order', labels: loc('Sales order', 'أمر بيع'), details: undefined },
      { ...base.items[0], kind: 'component', kindKey: 'oa.kind.component', id: 'core.sales_order', labels: loc('', ''), details: undefined },
      { ...base.items[0], kind: 'component', kindKey: 'oa.kind.component', id: 'core.unheard_of', labels: loc('', ''), details: undefined },
      { ...base.items[0], kind: 'role', kindKey: 'oa.kind.role', id: 'general_manager', labels: loc('General manager', 'المدير العام'), details: undefined },
      {
        ...base.items[0], kind: 'approval', kindKey: 'oa.kind.approval', id: 'large_sales_order_approval', labels: loc('Large sales order approval', 'اعتماد أمر بيع كبير'),
        details: {
          entity: 'sales_order', action: 'submit', selfApproval: false, conditional: true, conditions: [{ field: 'total_amount', op: 'gt', value: '75000' }],
          steps: [{ order: 1, approverRole: 'general_manager', mode: 'any_one', timeoutHours: 48, escalateToRole: null }],
        },
      },
    ];
    const view = { ...fixtureReview, currency: 'AED', sections: fixtureReview.sections.map((s) => (s.id === 'summary' ? { ...base, items } : s)) } as unknown as ReviewModel;
    for (const [l, words] of [['en', ['Sales orders', 'The total is more than AED 75,000', 'General manager']], ['ar', ['أوامر البيع', 'الإجمالي أكبر من AED 75,000', 'المدير العام']]] as const) {
      const out = mount(view, { decide: async () => ({ ok: true }) }, l).text();
      for (const w of words) expect(out).toContain(w);
      for (const code of ['sales_order', 'general_manager', 'total_amount', 'any_one', 'large_sales']) expect(out).not.toContain(code);
      expect(out).toContain('core.unheard_of'); // no words for it: still listed, never hidden
      act(() => root?.unmount()); host?.remove();
    }
  });
  it('shows the validity as a localized date, time and stated timezone', () => {
    const iso = (fixtureReview.sections.find((s) => s.id === 'cost') as { validUntil: string }).validUntil;
    for (const l of ['ar', 'en'] as const) {
      const expected = new Intl.DateTimeFormat(l, { year: 'numeric', month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'UTC', timeZoneName: 'short' }).format(new Date(iso));
      const out = mount(fixtureReview, { decide: async () => ({ ok: true }) }, l).text();
      expect(out).toContain(expected);
      expect(expected).toMatch(/UTC|GMT|غرينتش/);
      act(() => root?.unmount()); host?.remove();
    }
  });
});

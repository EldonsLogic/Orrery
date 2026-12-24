// @vitest-environment jsdom
// WEB-062: after a choice, what the owner has to do stands right under it; and a report is one line under "What is not covered".
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../../i18n';
import { fakePort, fixtureReview } from '../../approval/fixture';
import type { ApprovalPort, GapsSection, ReviewModel, SummarySection } from '../../approval/types';
import { InlineAskContext } from '../shell/inlineAsk';
import { OwnerApprovalView } from './OwnerApprovalView';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const LOCALES = ['en', 'ar'] as const;
let root: Root | null = null;
let host: HTMLElement;
afterEach(() => { act(() => root?.unmount()); host.remove(); root = null; });

const bar = vi.fn();
function mount(view: ReviewModel, l: 'ar' | 'en', { port = fakePort(), initialChoice }: { port?: ApprovalPort; initialChoice?: 'approve' } = {}) {
  bar.mockClear();
  host = document.body.appendChild(document.createElement('div'));
  root = createRoot(host);
  act(() => root!.render(
    <NextIntlClientProvider locale={l} messages={messages[l]}>
      <InlineAskContext.Provider value={bar}>
        <OwnerApprovalView view={view} port={port} initialChoice={initialChoice} stepUp={<input id="code" />} beforePlan={<p id="lacks">x</p>} />
      </InlineAskContext.Provider>
    </NextIntlClientProvider>,
  ));
}
const click = (el: Element) => act(async () => (el as HTMLElement).click());
const button = (label: string) => [...host.querySelectorAll('button')].find((b) => b.textContent!.includes(label))!;
const before = (a: Element, b: Element) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
const plain = (s: string) => s.replace(/[\u2068\u2069]/g, '');

describe('after the choice', () => {
  const open = async (l: 'ar' | 'en', key: 'approve' | 'request_changes') => {
    const m = messages[l].ownerApproval;
    mount(fixtureReview, l);
    await click(button(m.decision[key]));
    return { m, send: button(m.ui.submit.replace('{decision}', m.decision[key])), form: host.querySelector('#oa-decide')!.closest('section')! };
  };

  it.each(LOCALES)('the ticks, what the approval covers, the code and Send follow it, in this order, with nothing long between (%s)', async (l) => {
    const { m, send, form } = await open(l, 'approve');
    const ticks = [...form.querySelectorAll('fieldset input')];
    const covers = [...form.querySelectorAll('p')].find((p) => p.textContent!.includes(m.ui.covers))!;
    const steps = [button(m.decision.reject), ...ticks, covers, form.querySelector('#code')!, send];
    expect(ticks).toHaveLength(3);
    steps.slice(1).forEach((el, i) => expect(before(steps[i]!, el), `${i}`).toBe(true));
    // the long list of what the page leaves out, and the note nobody has to write, come after Send
    const long = form.querySelector('#oa-not-listed')!;
    expect(long.textContent).toContain(m.summary.not_shown_notice);
    expect(long.textContent).toContain(m.summary.not_shown.branding);
    expect(before(send, long)).toBe(true);
    expect(before(send, form.querySelector('input[maxlength]')!)).toBe(true);
    // and one tap from the sentence above Send, with the focus
    expect(covers.querySelector('a')!.getAttribute('href')).toBe('#oa-not-listed');
    (long as HTMLElement).focus();
    expect(document.activeElement).toBe(long);
  });

  it.each(LOCALES)('what the plan does not cover still stands before the choice (%s)', async (l) => {
    const { m } = await open(l, 'approve');
    expect(before(host.querySelector('#lacks')!, button(m.decision.approve))).toBe(true);
  });

  it.each(LOCALES)('the focus goes to the first thing to do, and only when the owner chose (%s)', async (l) => {
    const { m } = await open(l, 'approve');
    expect(document.activeElement).toBe(host.querySelector('fieldset input'));
    await click(button(m.decision.request_changes));
    expect(document.activeElement).toBe(host.querySelector('select')); // a reason to pick comes first there
    act(() => root!.unmount());
    host.remove();
    mount(fixtureReview, l, { initialChoice: 'approve' });
    expect(document.activeElement).toBe(document.body);
  });

  it('a request for changes keeps its note above Send: it says what to change', async () => {
    const { send, form } = await open('en', 'request_changes');
    expect(before(form.querySelector('input[maxlength]')!, send)).toBe(true);
  });

  it('a note written below Send goes with the approval', async () => {
    const port = fakePort();
    mount(fixtureReview, 'en', { port });
    const T = messages.en.ownerApproval;
    await click(button(T.decision.approve));
    for (const c of host.querySelectorAll('fieldset input')) await click(c);
    const note = host.querySelector<HTMLInputElement>('input[maxlength]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(note, 'as agreed');
      note.dispatchEvent(new Event('input', { bubbles: true }));
    });
    await click(button(T.ui.submit.replace('{decision}', T.decision.approve)));
    expect(port.calls.map((c) => [c.decision, c.note, c.confirmations.length])).toEqual([['approve', 'as agreed', 3]]);
  });

  it.each([[{ top: 500, bottom: 1300 }, 1], [{ top: 100, bottom: 700 }, 0]] as const)('brings the whole form into sight when its end is out of it (%j)', async (rect, times) => {
    const scroll = vi.fn();
    HTMLElement.prototype.scrollIntoView = scroll;
    const box = vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue(rect as DOMRect);
    await open('en', 'approve');
    expect(scroll.mock.calls).toEqual(Array(times).fill([{ block: 'start' }]));
    box.mockRestore();
  });

  it.each(LOCALES)('the "Ask Seshna" bar is away while the form is open, and back after it (%s)', async (l) => {
    const m = messages[l].ownerApproval;
    mount(fixtureReview, l);
    expect(bar.mock.lastCall).toEqual([false]);
    await click(button(m.decision.approve));
    expect(bar.mock.lastCall).toEqual([true]);
    for (const c of host.querySelectorAll('fieldset input')) await click(c);
    await click(button(m.ui.submit.replace('{decision}', m.decision.approve)));
    expect(bar.mock.lastCall).toEqual([false]);
    act(() => root!.unmount());
    host.remove();
    mount(fixtureReview, l);
    await click(button(m.decision.approve));
    expect(bar.mock.lastCall).toEqual([true]);
    act(() => root!.unmount()); // the owner leaves with the form open: the next page has its bar
    expect(bar.mock.lastCall).toEqual([false]);
    root = null;
  });
});

describe('one line per report', () => {
  // The plan as its template has it: each report once by itself and once as the module that makes it.
  const plan = JSON.parse(readFileSync(join(__dirname, '../../../../../services/discovery/templates/trading-distribution/blueprint.template.json'), 'utf8')) as
    { reports: { id: string; labels: { en: string; ar: string } }[]; components: { id: string }[] };
  const row = (kind: string, ref: string, status = 'uncovered') => ({ kindKey: `oa.gap.kind.${kind}`, status, statusKey: `oa.gap.status.${status}`, ref });
  const modules = plan.components.filter((c) => c.id.startsWith('reports.')).map((c) => row('component', c.id));
  const reports = plan.reports.map((r) => row('report', r.id));
  const rest = [row('component', 'restaurant.kitchen'), row('platform', 'platform.roles')];
  const count = (items: GapsSection['items']) => ({ covered: 43, partial: items.filter((g) => g.status === 'partial').length, uncovered: items.filter((g) => g.status === 'uncovered').length, not_analysed: items.filter((g) => g.status === 'not_analysed').length });
  const withGaps = (items: GapsSection['items']): ReviewModel => ({ ...fixtureReview, sections: fixtureReview.sections.map((s) =>
    s.id === 'gaps' ? { ...s, items, counts: count(items), blocksProductionKey: 'oa.gaps.blocks_production' }
      : s.id === 'summary' ? { ...s, items: plan.reports.map((r) => ({ kind: 'report', kindKey: 'oa.kind.report', id: r.id, labels: { ...r.labels, cut: false }, untrustedText: true as const })) } as SummarySection : s) });
  const lines = () => [...host.querySelectorAll('section[aria-labelledby="oa-gaps"] li')].map((x) => plain(x.textContent!));
  const text = (sel: string) => plain(host.querySelector(sel)!.parentElement!.textContent!);
  const counts = (l: 'ar' | 'en', n: number) => messages[l].ownerApproval.ui.gapCounts.replace('{covered}', '43').replace('{partial}', '0').replace('{uncovered}', `${n}`);

  it('every report of the plan has its module, under the name this page joins them by', () => {
    expect(modules.map((g) => g.ref).sort()).toEqual(reports.map((g) => `reports.${g.ref}`).sort());
    expect(modules.length).toBeGreaterThan(4);
  });

  it.each(LOCALES)('has one name, says that it stands for both, and the count is the number of lines (%s)', (l) => {
    const m = messages[l].ownerApproval;
    mount(withGaps([...modules, ...rest, ...reports]), l);
    expect(lines()).toHaveLength(reports.length + rest.length);
    for (const r of plan.reports) {
      const mine = lines().filter((x) => x.includes(r.labels[l]));
      expect(mine, r.id).toHaveLength(1);
      expect(mine[0]).toContain(`${m.gap.kind.report}: ${r.labels[l]}`);
      expect(mine[0]).toContain(m.gap.both);
    }
    expect(lines().filter((x) => x.includes(m.gap.both))).toHaveLength(reports.length); // no other line says so
    for (const at of ['#oa-gaps', '#oa-glance']) expect(text(at), at).toContain(counts(l, reports.length + rest.length));
    // the sentence on what keeps the plan back counts the same lines
    expect(text('#oa-glance')).toContain(m.glance.others.replace('{count}', `${reports.length + rest.length - 4}`));
  });

  it.each(LOCALES)('a report and its module that stand differently stay two lines, and so does one without the other (%s)', (l) => {
    const m = messages[l].ownerApproval;
    const [a, b, c, d] = reports;
    mount(withGaps([modules.find((x) => x.ref === `reports.${a!.ref}`)!, { ...a!, status: 'partial', statusKey: 'oa.gap.status.partial' }, b!, row('component', `reports.${c!.ref}`),
      { ...d!, cut: true }, { ...row('component', `reports.${d!.ref}`), cut: true }]), l); // a shortened name may belong to another report
    expect(lines()).toHaveLength(6);
    expect(lines().join()).not.toContain(m.gap.both);
  });

  it.each(LOCALES)('a part that nobody has checked yet is in the count too (%s)', (l) => {
    const m = messages[l].ownerApproval;
    mount(withGaps([row('business', 'business.needs', 'not_analysed'), ...modules, ...reports]), l);
    expect(lines()).toHaveLength(reports.length + 1);
    const want = m.ui.gapCountsUnchecked.replace('{covered}', '43').replace('{partial}', '0').replace('{uncovered}', `${reports.length}`).replace('{not_analysed}', '1');
    for (const at of ['#oa-gaps', '#oa-glance']) expect(text(at), at).toContain(want);
  });
});

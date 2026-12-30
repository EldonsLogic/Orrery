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

  const fold = (label: string) => [...host.querySelectorAll('details')].find((d) => d.querySelector('summary')!.textContent === label)!;
  const type = (value: string) => act(async () => {
    const note = host.querySelector<HTMLInputElement>('input[maxlength]')!;
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(note, value);
    note.dispatchEvent(new Event('input', { bubbles: true }));
  });

  it.each(LOCALES)('the ticks, what the approval covers, the code and Send follow it, in this order, with nothing long open between (%s)', async (l) => {
    const { m, send, form } = await open(l, 'approve');
    const ticks = [...form.querySelectorAll('fieldset input')];
    const covers = [...form.querySelectorAll('p')].find((p) => p.textContent === m.ui.covers)!;
    const steps = [button(m.decision.reject), ...ticks, covers, fold(m.ui.notListed), fold(m.ui.addNote), form.querySelector('#code')!, send];
    expect(ticks).toHaveLength(3);
    steps.slice(1).forEach((el, i) => expect(before(steps[i]!, el), `${i}`).toBe(true));
    expect(form.lastElementChild!.lastElementChild!.lastElementChild).toBe(send); // nothing to read or fill in below it
    expect(form.querySelectorAll('details[open]')).toHaveLength(0);
  });

  it.each(LOCALES)('what the page leaves out opens in full right under that sentence, above Send (%s)', async (l) => {
    const { m, form } = await open(l, 'approve');
    const covers = [...form.querySelectorAll('p')].find((p) => p.textContent === m.ui.covers)!;
    const more = fold(m.ui.notListed);
    expect(covers.closest('details')).toBeNull(); // the sentence itself is always there
    expect(covers.nextElementSibling).toBe(more);
    for (const words of [m.summary.not_shown_notice, m.summary.not_shown.branding]) expect(more.querySelector('p')!.textContent).toContain(words);
    await click(more.querySelector('summary')!);
    expect(more.open).toBe(true);
    expect(form.querySelector('a[href="#oa-not-listed"]')).toBeNull(); // it opens there; nothing jumps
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

  it('a request for changes shows its note at once, above Send: it says what to change', async () => {
    const { send, form } = await open('en', 'request_changes');
    const note = form.querySelector('input[maxlength]')!;
    expect(before(note, send)).toBe(true);
    expect(note.closest('details')).toBeNull();
  });

  it.each(LOCALES)('the note opens above Send, stays open while it is written, and goes with the approval even when shut again (%s)', async (l) => {
    const port = fakePort();
    mount(fixtureReview, l, { port });
    const T = messages[l].ownerApproval;
    await click(button(T.decision.approve));
    const note = fold(T.ui.addNote);
    await click(note.querySelector('summary')!);
    for (const words of ['as', 'as agreed']) {
      await type(words);
      expect([fold(T.ui.addNote) === note, note.open, note.querySelector('input')!.value]).toEqual([true, true, words]);
    }
    for (const c of host.querySelectorAll('fieldset input')) await click(c);
    expect(note.open).toBe(true);
    await click(note.querySelector('summary')!);
    expect(note.open).toBe(false);
    await click(button(T.ui.submit.replace('{decision}', T.decision.approve)));
    expect(port.calls.map((c) => [c.decision, c.note, c.confirmations.length])).toEqual([['approve', 'as agreed', 3]]);
  });

  it.each(LOCALES)('a second tap on the same choice brings the owner back to the first thing to do (%s)', async (l) => {
    const { m, send } = await open(l, 'approve');
    act(() => host.querySelector<HTMLElement>('#code')!.focus());
    expect(before(host.querySelector('fieldset input')!, send)).toBe(true);
    await click(button(m.decision.approve));
    expect(document.activeElement).toBe(host.querySelector('fieldset input'));
  });

  it.each(LOCALES)('and keeps the ticks, the note and the code: it only moves the focus (%s)', async (l) => {
    const port = fakePort();
    mount(fixtureReview, l, { port });
    const T = messages[l].ownerApproval;
    const ticks = () => [...host.querySelectorAll<HTMLInputElement>('fieldset input')];
    await click(button(T.decision.approve));
    await click(fold(T.ui.addNote).querySelector('summary')!);
    await type('as agreed');
    await click(ticks()[0]!);
    await click(ticks()[1]!);
    const code = host.querySelector<HTMLInputElement>('#code')!;
    code.value = '123456';
    await click(button(T.decision.approve));
    expect(document.activeElement).toBe(ticks()[0]);
    expect(ticks().map((c) => c.checked)).toEqual([true, true, false]);
    expect([fold(T.ui.addNote).open, host.querySelector<HTMLInputElement>('input[maxlength]')!.value]).toEqual([true, 'as agreed']);
    expect([host.querySelector('#code') === code, code.value]).toEqual([true, '123456']);
    await click(ticks()[2]!);
    await click(button(T.ui.submit.replace('{decision}', T.decision.approve)));
    expect(port.calls.map((c) => [c.decision, c.note, c.confirmations.length])).toEqual([['approve', 'as agreed', 3]]);
  });

  it.each(LOCALES)('another choice starts empty, and so does the first one after it (%s)', async (l) => {
    const { m } = await open(l, 'approve');
    await type('as agreed');
    await click(host.querySelector('fieldset input')!);
    await click(button(m.decision.request_changes));
    expect(host.querySelector<HTMLInputElement>('input[maxlength]')!.value).toBe('');
    await type('other');
    await click(button(m.decision.approve));
    expect(host.querySelector<HTMLInputElement>('input[maxlength]')!.value).toBe('');
    expect(host.querySelectorAll('fieldset input:checked')).toHaveLength(0);
  });

  it.each(LOCALES)('a note that the approval asks for stands open and says so, and Send waits for it (%s)', async (l) => {
    const port = fakePort();
    mount({ ...fixtureReview, decisions: fixtureReview.decisions.map((d) => ({ ...d, noteRequired: d.key === 'approve' })) }, l, { port });
    const T = messages[l].ownerApproval;
    await click(button(T.decision.approve));
    const note = host.querySelector<HTMLInputElement>('input[maxlength]')!;
    const send = button(T.ui.submit.replace('{decision}', T.decision.approve));
    expect([note.closest('details'), fold(T.ui.addNote), before(note, send)]).toEqual([null, undefined, true]);
    expect([note.labels![0]!.textContent, note.required]).toEqual([T.ui.noteNeeded, true]);
    for (const c of host.querySelectorAll('fieldset input')) await click(c);
    expect(send.disabled).toBe(true);
    await type('as agreed');
    expect(send.disabled).toBe(false);
    await click(button(T.decision.reject)); // here the note is free to leave out
    expect([host.querySelector<HTMLInputElement>('input[maxlength]')!.labels![0]!.textContent, host.querySelector<HTMLInputElement>('input[maxlength]')!.required]).toEqual([T.ui.note, false]);
  });

  it('what opens under a name or under the choice is tall enough for a finger, and keeps its arrow', () => {
    const css = readFileSync(join(__dirname, 'Approval.module.css'), 'utf8');
    const rule = /\.fold > summary \{([^}]*)\}/.exec(css)![1]!;
    for (const line of ['box-sizing: border-box', 'min-block-size: var(--touch-target)']) expect(rule).toContain(line);
    expect(rule).not.toContain('display');
  });

  it.each([[{ top: 500, bottom: 1300 }, 1], [{ top: 100, bottom: 700 }, 0]] as const)('brings the whole form into sight when its end is out of it (%j)', async (rect, times) => {
    const scroll = vi.fn();
    HTMLElement.prototype.scrollIntoView = scroll;
    const box = vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue(rect as DOMRect);
    await open('en', 'approve');
    expect(scroll.mock.calls).toEqual(Array(times).fill([{ block: 'start' }]));
    box.mockRestore();
  });

  it.each(['approve', 'request_changes', 'reject'] as const)('the "Ask Seshna" bar is away for each choice (%s)', async (key) => {
    mount(fixtureReview, 'en');
    await click(button(messages.en.ownerApproval.decision[key]));
    expect(bar.mock.lastCall).toEqual([true]);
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
  const withGaps = (items: GapsSection['items'], modulesToo = false, moreItems = 0): ReviewModel => ({ ...fixtureReview, sections: fixtureReview.sections.map((s) =>
    s.id === 'gaps' ? { ...s, items, moreItems, counts: count(items), blocksProductionKey: 'oa.gaps.blocks_production' }
      : s.id === 'summary' ? { ...s, items: [
        ...plan.reports.map((r) => ({ kind: 'report', kindKey: 'oa.kind.report', id: r.id, labels: { ...r.labels, cut: false }, untrustedText: true as const })),
        ...(modulesToo ? plan.components.map((c) => ({ kind: 'component', kindKey: 'oa.kind.component', id: c.id, labels: { en: '', ar: '', cut: false }, untrustedText: true as const })) : []),
      ] } as SummarySection : s) });
  const lines = () => [...host.querySelectorAll('section[aria-labelledby="oa-gaps"] li')].map((x) => plain(x.textContent!));
  const text = (sel: string) => plain(host.querySelector(sel)!.parentElement!.textContent!);
  const counts = (l: 'ar' | 'en', n: number, covered = 43, partial = 0) => messages[l].ownerApproval.ui.gapCounts.replace('{covered}', `${covered}`).replace('{partial}', `${partial}`).replace('{uncovered}', `${n}`);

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
      expect(mine[0]).toContain(r.id === 'vat_summary' ? plain(m.gap.item.report.vat_summary) : `${m.gap.kind.report}: ${r.labels[l]}`);
      expect(mine[0]).toContain(m.gap.both);
    }
    expect(lines().filter((x) => x.includes(m.gap.both))).toHaveLength(reports.length); // no other line says so
    for (const at of ['#oa-gaps', '#oa-glance']) expect(text(at), at).toContain(counts(l, reports.length + rest.length));
    // the sentence on what keeps the plan back counts the same lines
    expect(text('#oa-glance')).toContain(m.glance.others.replace('{count}', `${reports.length + rest.length - 4}`));
  });

  it.each(LOCALES)('a covered report counts once too, like the lines, also when nothing is open (%s)', (l) => {
    const [a, b, c] = reports;
    const partly = { ...b!, status: 'partial', statusKey: 'oa.gap.status.partial' }; // its module is covered: two parts that stand differently
    const alone = row('component', `reports.${c!.ref}`); // here the report is covered and its module is not
    mount(withGaps([modules.find((x) => x.ref === `reports.${a!.ref}`)!, alone, ...rest, a!, partly], true), l);
    for (const at of ['#oa-gaps', '#oa-glance']) expect(text(at), at).toContain(counts(l, 2 + rest.length, 43 - (reports.length - 3), 1));
    act(() => root!.unmount());
    host.remove();
    mount(withGaps([], true), l);
    expect(text('#oa-gaps')).toContain(counts(l, 0, 43 - reports.length));
  });

  it('a covered part is only taken off where the page can tell: not without the module, and not from a list that is cut short', () => {
    mount(withGaps(rest), 'en');
    expect(text('#oa-gaps')).toContain(counts('en', rest.length));
    act(() => root!.unmount());
    host.remove();
    mount(withGaps(rest, true, 3), 'en');
    expect(text('#oa-gaps')).toContain(counts('en', rest.length));
  });

  it.each(LOCALES)('a report and its module that stand differently stay two lines, and so does one without the other (%s)', (l) => {
    const m = messages[l].ownerApproval;
    const [a, b, c, d] = reports;
    mount(withGaps([modules.find((x) => x.ref === `reports.${a!.ref}`)!, { ...a!, status: 'partial', statusKey: 'oa.gap.status.partial' }, b!, row('component', `reports.${c!.ref}`),
      { ...d!, cut: true }, { ...row('component', `reports.${d!.ref}`), cut: true }]), l); // a shortened name may belong to another report
    expect(lines()).toHaveLength(6);
    expect(lines().join()).not.toContain(m.gap.both);
  });

  it.each(LOCALES)('only a report and a module are joined: another part with the same id has its own line (%s)', (l) => {
    const [a, b] = reports;
    mount(withGaps([row('component', `reports.${a!.ref}`), row('entity', a!.ref), row('entity', `reports.${b!.ref}`), b!]), l);
    expect(lines()).toHaveLength(4);
    expect(lines().join()).not.toContain(messages[l].ownerApproval.gap.both);
  });

  it.each(LOCALES)('a tax need that is open is one line, and its module does not count as covered (%s)', (l) => {
    const m = messages[l].ownerApproval;
    const vat = reports.find((r) => r.ref === 'vat_summary')!;
    const others = reports.length - 1; // covered, each with its module
    for (const [mode, own] of [['zatca_phase2', 1], ['zatca_phase1', 1], ['uae_e_invoicing', 0]] as const) { // the plans of the other countries name no module for it
      mount(withGaps([row('compliance', `einvoicing.${mode}`), vat, ...rest], true), l);
      expect(lines(), mode).toHaveLength(2 + rest.length);
      expect(lines()).toContain(plain(`${m.gap.status.uncovered} ${m.gap.item.einvoicing[mode]}`));
      expect(lines().filter((x) => x.includes(m.gap.both))).toHaveLength(0);
      for (const at of ['#oa-gaps', '#oa-glance']) expect(text(at), at).toContain(counts(l, 2 + rest.length, 43 - others - 1 - own));
      expect(text('#oa-glance')).toContain(m.gap.short.einvoicing[mode]);
      // the report says why it is not covered, as the other rows do, and the summary names it
      expect(lines()).toContain(plain(`${m.gap.status.uncovered} ${m.gap.item.report.vat_summary}`));
      expect(text('#oa-glance')).toContain(m.gap.short.report.vat_summary);
      act(() => root!.unmount());
      host.remove();
    }
    mount(withGaps([row('compliance', 'einvoicing.zatca_phase2'), vat], true, 3), l); // a list that was cut short cannot show it
    expect(text('#oa-gaps')).toContain(counts(l, 2));
  });

  it.each(LOCALES)('a part that nobody has checked yet is in the count too (%s)', (l) => {
    const m = messages[l].ownerApproval;
    mount(withGaps([row('business', 'business.needs', 'not_analysed'), ...modules, ...reports]), l);
    expect(lines()).toHaveLength(reports.length + 1);
    const want = m.ui.gapCountsUnchecked.replace('{covered}', '43').replace('{partial}', '0').replace('{uncovered}', `${reports.length}`).replace('{not_analysed}', '1');
    for (const at of ['#oa-gaps', '#oa-glance']) expect(text(at), at).toContain(want);
  });
});

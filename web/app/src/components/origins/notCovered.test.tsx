// @vitest-environment jsdom
// WEB-062: what the plan does not cover for the owner's kind of business.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../../i18n';
import { fixtureReview } from '../../approval/fixture';
import { LiveApproval } from '../../approval/LiveApproval';
import approval from '../approval/Approval.module.css';
import { fixtureBlueprint } from '../../blueprint/fixture';
import { parseNotCovered, type NotCovered as Data } from '../../blueprint/notCovered';
import { parseOrigins } from '../../blueprint/origins';
import { LiveBlueprint } from '../blueprint/LiveBlueprint';
import { NotCovered } from './NotCovered';
import { PlanOrigins } from './PlanOrigins';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const listed: Data = {
  kind: 'listed',
  note: { en: 'Our first list, not yet checked with owners in this sector.', ar: 'قائمتنا الأولى، ولم نراجعها بعد مع أصحاب شركات في هذا القطاع.' },
  needs: [
    { ref: 'restaurant.kitchen', label: { en: 'Kitchen', ar: 'المطبخ' }, request: 'CR-0123456789abcdef' },
    { ref: 'sales.till', label: { en: 'Till', ar: 'نقطة البيع' }, request: 'CR-fedcba9876543210' },
  ],
  mayNotNeed: [{ en: 'Sales quote', ar: 'عرض سعر' }, { en: 'Price list', ar: 'قائمة أسعار' }],
};
let root: Root | null = null;
let host: HTMLElement | null = null;
afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  vi.unstubAllGlobals();
});
async function mount(ui: React.ReactNode, locale: 'ar' | 'en' = 'en') {
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  await act(async () => root!.render(<NextIntlClientProvider locale={locale} messages={messages[locale]}>{ui}</NextIntlClientProvider>));
  return host;
}

describe('what the plan does not cover', () => {
  it.each([
    ['en', ['Kitchen', 'Till'], 'Sales quote and Price list'],
    ['ar', ['المطبخ', 'نقطة البيع'], 'عرض سعر وقائمة أسعار'],
  ] as const)('lists each need with its request, whose list it is, and what may not be needed (%s)', async (locale, names, extra) => {
    const el = await mount(<NotCovered data={listed} />, locale);
    const rows = [...el.querySelectorAll('li')].map((li) => li.textContent!);
    expect(rows).toHaveLength(2);
    names.forEach((name, i) => expect(rows[i]).toContain(name));
    expect(rows[0]).toContain('CR-01234567');
    expect(rows[0]).not.toContain('CR-012345678'); // the short code
    expect(rows[0]).toContain({ en: 'In this demo nobody works on it.', ar: 'ولا أحد يعمل عليه في هذا العرض التجريبي.' }[locale]);
    expect(el.querySelector('h2')!.textContent).toBe(messages[locale].notCovered.title);
    expect(el.textContent).toContain(listed.note[locale]);
    expect(el.textContent).toContain(extra);
  });
  it.each([listed, { kind: 'person', words: 'A clinic' }, { kind: 'person' }, { kind: 'unknown' }] as const)('says that what is missing has no price, as the quote behind the page does (%#)', async (data) => {
    for (const locale of ['en', 'ar'] as const) {
      expect((await mount(<NotCovered data={data} />, locale)).textContent).toContain(messages[locale].notCovered.notPriced);
      act(() => root?.unmount());
      host?.remove();
    }
  });
  it('shows the own words of another business as plain text and lists no need', async () => {
    const el = await mount(<NotCovered data={{ kind: 'person', words: 'A <b>dental</b> clinic, call …' }} />);
    expect(el.textContent).toContain('in your own words: “A <b>dental</b> clinic, call …”');
    expect(el.textContent).toContain('We have no list for it, so we cannot say what is missing.');
    expect(el.querySelector('li, b')).toBeNull();
    act(() => root?.unmount());
    host?.remove();
    expect((await mount(<NotCovered data={{ kind: 'person' }} />)).textContent).toContain(messages.en.notCovered.personNoWords);
  });
  it('says that nobody knows the kind of business, and shows nothing for a trading company', async () => {
    expect((await mount(<NotCovered data={{ kind: 'unknown' }} />)).textContent).toContain(messages.en.notCovered.unknown);
    act(() => root?.unmount());
    host?.remove();
    expect((await mount(<NotCovered data={null} />)).textContent).toBe('');
  });
  it.each([undefined, 'x', [], {}, { kind: 'listed' }, { ...listed, note: null }, { ...listed, needs: [{ ref: 'x' }] }, { ...listed, mayNotNeed: ['x'] }, { kind: 'person', words: 3 }])(
    'says so when the list is missing or malformed (%j)', async (notCovered) => {
      expect(parseNotCovered({ notCovered })).toBe('bad');
      expect((await mount(<NotCovered data="bad" />)).textContent).toContain(messages.en.notCovered.unavailable);
    });
  it.each(['en', 'ar'] as const)('says nothing that would need a person to follow up (%s)', (locale) => {
    const said = [...Object.values(messages[locale].notCovered), messages[locale].planOrigins.needsVatCheck, messages[locale].planOrigins.needsNoVat];
    expect(said.filter((x) => /person|team|فريق/.test(x))).toEqual([]);
  });
  it('accepts what the host sends', () => {
    for (const v of [null, listed, { kind: 'unknown' }, { kind: 'person', words: 'x' }]) expect(parseNotCovered({ notCovered: v })).toEqual(v);
  });
});

describe('on the plan screens', () => {
  const services = { url: 'http://127.0.0.1:8766', token: 't'.repeat(32) };
  const serve = (body: object, notCovered: Data | null = listed) => vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ ...body, origins: [], canCorrect: true, notCovered }))));
  const before = (a: Element, b: Element) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
  const block = (el: Element) => el.querySelector('section[aria-labelledby="not-covered-h"]');
  const count = (el: Element, words: string) => el.textContent!.split(words).length - 1;
  const levels = (el: Element) => [...el.querySelectorAll('h1,h2,h3,h4')].map((h) => Number(h.tagName[1]));
  const steps = (el: Element) => levels(el).slice(1).map((n, i) => n - levels(el)[i]!);
  /** The plan's own list of open parts holds the needs of the kind of business too, by their references. */
  const review = { ...fixtureReview, sections: fixtureReview.sections.map((s) => s.id !== 'gaps' || !('items' in s) ? s : { ...s, items: [...s.items,
    ...listed.needs.map((n) => ({ kindKey: 'oa.gap.kind.component', status: 'uncovered', statusKey: 'oa.gap.status.uncovered', ref: n.ref }))] }) };
  it('stands on the Blueprint screen for the owner, never for a department', async () => {
    serve({ status: 'draft', blueprint: fixtureBlueprint });
    expect((await mount(<LiveBlueprint services={services} roles={['owner']} locale="en" />)).textContent).toContain('Kitchen');
    act(() => root?.unmount());
    host?.remove();
    expect((await mount(<LiveBlueprint services={services} roles={['sales_rep']} locale="en" />)).textContent).not.toContain('Kitchen');
  });
  it.each(['en', 'ar'] as const)('is read on the approval screen after the summary and before the approve button (%s)', async (l) => {
    serve({ status: 'review', view: review });
    const el = await mount(<LiveApproval services={services} />, l);
    const approve = [...el.querySelectorAll('button')].find((b) => b.textContent === messages[l].ownerApproval.decision.approve)!;
    expect(before(el.querySelector('#oa-glance')!, block(el)!)).toBe(true);
    for (const later of [approve, el.querySelector('#oa-decide')!, el.querySelector('#oa-origins')!, el.querySelector('#oa-gaps')!]) expect(before(block(el)!, later), later.outerHTML).toBe(true);
    for (const words of [messages[l].notCovered.intro, listed.note[l], ...listed.needs.map((n) => n.request.slice(0, 11))]) expect(count(el, words), words).toBe(1); // the list below does not say it again
    expect(levels(el)[0]).toBe(1);
    expect(Math.max(...steps(el)), levels(el).join()).toBe(1);
  });
  it.each(['en', 'ar'] as const)('is read on the plan screen before the lines of the plan, and nothing is decided there (%s)', async (l) => {
    serve({ status: 'draft', blueprint: fixtureBlueprint });
    const el = await mount(<LiveBlueprint services={services} roles={['owner']} locale={l} />, l);
    expect(before(block(el)!, el.querySelector('#origins-h')!)).toBe(true);
    expect(el.querySelector('button')).toBeNull();
    for (const words of [messages[l].notCovered.intro, ...listed.needs.map((n) => n.label[l])]) expect(count(el, words), words).toBe(1);
    expect(levels(el)[0]).toBe(1);
    expect(Math.max(...steps(el)), levels(el).join()).toBe(1);
  });
  it.each(['en', 'ar'] as const)('the plan calls each part that a kind of business needs by the name of our list (%s)', async (l) => {
    const file = join(__dirname, '../../../../../services/discovery/templates/trading-distribution/sector_needs.json');
    const sectors = JSON.parse(readFileSync(file, 'utf8')).sectors as Record<string, { needs: { ref: string; labels: { en: string; ar: string } }[] }>;
    const needs = Object.values(sectors).flatMap((s) => s.needs);
    expect(needs.length).toBeGreaterThan(5);
    const gap = { kindKey: 'oa.gap.kind.component', status: 'uncovered', statusKey: 'oa.gap.status.uncovered' };
    const sections = fixtureReview.sections.map((s) => s.id === 'gaps' ? { ...s, items: needs.map((n) => ({ ...gap, ref: n.ref })) }
      : s.id === 'cost' && 'unpriced' in s ? { ...s, unpriced: needs.map((n) => ({ requirement: `component:${n.ref}` })) } : s);
    serve({ status: 'review', view: { ...fixtureReview, sections } });
    const el = await mount(<LiveApproval services={services} />, l);
    const m = messages[l].ownerApproval;
    const rows = (id: string) => [...el.querySelectorAll(`section[aria-labelledby="${id}"] li`)].map((li) => li.textContent!.replace(/[\u2068\u2069]/g, ''));
    expect(rows('oa-gaps')).toEqual(needs.map((n) => `${m.gap.status.uncovered} ${m.gap.kind.component}: ${n.labels[l]}`));
    expect(rows('oa-cost').slice(-needs.length)).toEqual(needs.map((n) => m.ui.unpricedItem.replace('{ref}', `${m.gap.kind.component}: ${n.labels[l]}`)));
  });
  it('stays on an approved plan, after what to do next', async () => {
    serve({ status: 'review', view: { ...review, canDecide: false, state: { value: 'approved', labelKey: 'oa.state.approved' }, buildStateKey: 'oa.build.owner_approved', decisions: [] } });
    const el = await mount(<LiveApproval services={services} />);
    expect(before(el.querySelector('#oa-glance')!, block(el)!)).toBe(true);
    expect(before(block(el)!, el.querySelector('#oa-origins')!)).toBe(true);
  });
  it.each([
    ['missing', undefined],
    ['broken', { ...listed, needs: [{ ref: 'x' }] }],
  ])('warns before the approve button when the list is %s, once', async (_, notCovered) => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ status: 'review', view: review, origins: [], canCorrect: true, notCovered }))));
    const el = await mount(<LiveApproval services={services} />);
    expect(count(el, messages.en.notCovered.unavailable)).toBe(1);
    const warning = [...el.querySelectorAll('[role="alert"]')].find((x) => x.textContent!.includes(messages.en.notCovered.unavailable))!;
    const approve = [...el.querySelectorAll('button')].find((b) => b.textContent === messages.en.ownerApproval.decision.approve)!;
    expect(before(el.querySelector('#oa-glance')!, warning)).toBe(true);
    expect(before(warning, approve)).toBe(true);
  });
  it.each([
    ['stands below the summary at every width when there is such a list', listed, true],
    ['keeps its place beside the summary when there is none', null, false],
  ] as const)('the decision %s', async (_, notCovered, stacked) => {
    serve({ status: 'review', view: review }, notCovered);
    const page = (await mount(<LiveApproval services={services} />)).querySelector('section[aria-labelledby="oa-title"]')!;
    expect(approval.stacked).toBeTruthy();
    expect(page.classList.contains(approval.stacked!)).toBe(stacked);
  });
  it.each(['en', 'ar'] as const)('leaves no empty block on either screen when the plan covers the kind of business (%s)', async (l) => {
    serve({ status: 'review', view: fixtureReview }, null);
    const el = await mount(<LiveApproval services={services} />, l);
    expect(block(el)).toBeNull();
    expect(el.textContent).not.toContain(messages[l].notCovered.title + messages[l].notCovered.intro);
    const summary = el.querySelector('section[aria-labelledby="oa-glance"]')!;
    expect(summary.nextElementSibling!.getAttribute('aria-labelledby')).toBe('oa-decide'); // the decision comes right after the summary
    expect([...el.querySelectorAll('div, section')].filter((x) => x.childNodes.length === 0)).toEqual([]);
    act(() => root?.unmount());
    host?.remove();
    serve({ status: 'draft', blueprint: fixtureBlueprint }, null);
    expect(block(await mount(<LiveBlueprint services={services} roles={['owner']} locale={l} />, l))).toBeNull();
  });
});

describe('an answer about VAT in a country without it', () => {
  it.each(['en', 'ar'] as const)('says why the plan has an invoice, beside the words of the owner when there are any (%s)', async (locale) => {
    const words = messages[locale].planOrigins;
    const row = { id: 'q_vat_registered', status: 'held' as const, value: { en: 'No', ar: 'لا' }, needs: 'no_vat' as const };
    const text = async (r: object) => {
      const rows = parseOrigins({ origins: [r] })!.rows;
      const shown = (await mount(<PlanOrigins origins={{ rows, canCorrect: true }} />, locale)).querySelector('li')!.textContent!;
      act(() => root?.unmount());
      host?.remove();
      return shown;
    };
    const said = await text({ ...row, quote: 'yes we are' });
    expect(said).toContain('yes we are');
    expect(said).toContain(words.needsNoVat);
    const open = await text(row);
    expect(open).toContain(words.needsNoVat);
    expect(open).not.toContain(words.noWords);
  });
});

describe('an open answer about VAT', () => {
  it.each(['en', 'ar'] as const)('is for a person, and is not shown as something the owner said (%s)', async (locale) => {
    const words = messages[locale].planOrigins;
    const rows = [{ id: 'q_vat_registered', status: 'held' as const, value: { en: 'No', ar: 'لا' }, needs: 'vat_check' as const }];
    expect(parseOrigins({ origins: rows })?.rows).toEqual(rows);
    const text = (await mount(<PlanOrigins origins={{ rows, canCorrect: true }} />, locale)).querySelector('li')!.textContent!;
    expect(text).toContain(words.needsVatCheck);
    expect(text).not.toContain(words.noWords);
  });
});

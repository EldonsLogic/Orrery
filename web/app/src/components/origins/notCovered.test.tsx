// @vitest-environment jsdom
// WEB-062: what the plan does not cover for the owner's kind of business.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../../i18n';
import { fixtureReview } from '../../approval/fixture';
import { LiveApproval } from '../../approval/LiveApproval';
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
  const serve = (body: object) => vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ ...body, origins: [], canCorrect: true, notCovered: listed }))));
  it('stands on the Blueprint screen for the owner, never for a department', async () => {
    serve({ status: 'draft', blueprint: fixtureBlueprint });
    expect((await mount(<LiveBlueprint services={services} roles={['owner']} locale="en" />)).textContent).toContain('Kitchen');
    act(() => root?.unmount());
    host?.remove();
    expect((await mount(<LiveBlueprint services={services} roles={['sales_rep']} locale="en" />)).textContent).not.toContain('Kitchen');
  });
  it('stands on the approval screen, before the lines of the plan', async () => {
    serve({ status: 'review', view: fixtureReview });
    const text = (await mount(<LiveApproval services={services} />)).textContent!;
    expect(text.indexOf('Kitchen')).toBeGreaterThan(-1);
    expect(text.indexOf('Kitchen')).toBeLessThan(text.lastIndexOf(messages.en.planOrigins.title)); // the summary at the top names those lines too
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

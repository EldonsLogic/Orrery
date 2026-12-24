// WEB-052: the owner approval screen shows BPL-074's BS-018 message with the uncovered items and the next step.
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../../i18n';
import { fakePort, fixtureReview, fixtureUncoveredReview } from '../../approval/fixture';
import type { ReviewModel } from '../../approval/types';
import { OwnerApprovalView } from './OwnerApprovalView';
import { parseBuildBlock } from '../../approval/buildBlock';

const page = (view: ReviewModel, locale: 'ar' | 'en') =>
  renderToString(
    <div dir={locale === 'ar' ? 'rtl' : 'ltr'}>
      <NextIntlClientProvider locale={locale} messages={messages[locale]}>
        <OwnerApprovalView view={view} port={fakePort()} />
      </NextIntlClientProvider>
    </div>,
  );
const labels = JSON.parse(readFileSync(new URL('../../../../../services/blueprint/build_state/labels.json', import.meta.url), 'utf8')) as Record<'ar' | 'en', Record<string, string>>;
const ITEMS = fixtureUncoveredReview.buildBlock?.items ?? [];
const sentence = (l: 'ar' | 'en', item: string) => labels[l]['bs.error.BS-018'].replace('{item}', item);
const kindLabel = (l: 'ar' | 'en', id: string) => (messages[l].ownerApproval.gap.kind as Record<string, string>)[id.split(':')[0] ?? ''];
const refOf = (id: string) => id.slice(id.indexOf(':') + 1);

describe('blocked-item message (BS-018)', () => {
  it('shows the message, every uncovered item and the next step for the blocked fixture, in both languages', () => {
    expect(ITEMS.length).toBeGreaterThan(1);
    for (const l of ['ar', 'en'] as const) {
      const out = page(fixtureUncoveredReview, l);
      const t = messages[l].ownerApproval.buildBlock;
      expect(out).toContain(t.title);
      expect(out).toContain(t.itemsHeading);
      for (const id of ITEMS) {
        expect(kindLabel(l, id)).toBeTruthy();                     // the gap kind is localized (WEB-052), never the raw `kind:` prefix
        expect(out).toContain(`${kindLabel(l, id)}: <bdi dir="ltr" class="`);
        expect(out).toContain(`>${refOf(id)}</bdi>`);
        expect(out).not.toContain(`>${id}<`);
      }
      // the fixture names two items, so the no-placeholder message shows; its second sentence is the next step, verbatim from the Blueprint catalogue
      const next = labels[l]['bs.error.BS-018.some'].split(/[.:،]\s/).pop() ?? '';
      expect(next.length).toBeGreaterThan(10);
      expect(out).toContain(next.replace(/\.$/, ''));
    }
  });
  it('uses the same words as the build-state catalogue (no drift)', () => {
    for (const l of ['ar', 'en'] as const) {
      const b = messages[l].ownerApproval.buildBlock;
      expect(b['BS-018'].replace('{item}', 'X')).toBe(sentence(l, 'X'));
      expect(b['BS-018Some']).toBe(labels[l]['bs.error.BS-018.some']);
    }
  });
  it('shows nothing about it when no item blocks going live', () => {
    const out = page(fixtureReview, 'en');
    expect(out).not.toContain(messages.en.ownerApproval.buildBlock.title);
  });
  it('renders item ids as isolated plain text, and an unknown code as the unknown label', () => {
    const out = page(fixtureUncoveredReview, 'ar');
    expect(out).toContain('<bdi dir="ltr"');
    const odd = page({ ...fixtureUncoveredReview, buildBlock: { code: 'BS-999', items: ['<b>x</b>'] } }, 'en');
    expect(odd).not.toContain('<b>x</b>');
    expect(odd).toContain(messages.en.ownerApproval.ui.unknownLabel);
  });
  it('does not name the engine and uses no hard-coded colours', () => {
    const css = readFileSync(new URL('./Approval.module.css', import.meta.url), 'utf8');
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b|rgba?\(/);
    expect(page(fixtureUncoveredReview, 'en')).not.toMatch(new RegExp(['fra' + 'ppe', 'ERP' + 'Next'].join('|'), 'i'));
  });

  it('shows the no-placeholder sentence and no list for none or several items, never a bare placeholder', () => {
    for (const l of ['ar', 'en'] as const) {
      for (const items of [[], ITEMS]) {
        const out = page({ ...fixtureUncoveredReview, buildBlock: { code: 'BS-018', items } }, l);
        expect(out).toContain(labels[l]['bs.error.BS-018.some']);
        expect(out).not.toMatch(/\{item\}|is not covered or not checked\./);
        expect(out.includes(messages[l].ownerApproval.buildBlock.itemsHeading)).toBe(items.length > 0);
      }
    }
    const one = page({ ...fixtureUncoveredReview, buildBlock: { code: 'BS-018', items: ['vat:vat.sa'] } }, 'en');
    expect(one).toContain(sentence('en', 'VAT: \u2068vat.sa\u2069'));
  });
  it('never shows an id that is not an identifier; markup or a placeholder gives the generic sentence and the gaps notice', () => {
    const hostile = '<img src=x onerror=alert(1)> {item}';
    for (const l of ['ar', 'en'] as const) {
      const out = page({ ...fixtureUncoveredReview, buildBlock: { code: 'BS-018', items: [hostile] } }, l);
      expect(out).not.toContain('<img');
      expect(out).not.toContain('onerror');
      expect(out).toContain(labels[l]['bs.error.BS-018.some']);
      expect(out).toContain(messages[l].ownerApproval.buildBlock.partial);
      expect(out).not.toContain(messages[l].ownerApproval.buildBlock.itemsHeading);
    }
  });
  it('an empty-string id is not an item: the generic sentence, never a blank item', () => {
    for (const l of ['ar', 'en'] as const) {
      const out = page({ ...fixtureUncoveredReview, buildBlock: { code: 'BS-018', items: [''] } }, l);
      expect(out).toContain(labels[l]['bs.error.BS-018.some']);
      expect(out).not.toMatch(/<li><\/li>|: \u2068\u2069/);
    }
    expect(parseBuildBlock({ code: 'BS-018', items: [''] })).toEqual({ code: 'BS-018', items: [], partial: true });
  });
  it('an id with an empty kind or empty ref (`vat:`, `:x`) or no colon is not an item, never a blank-ref line', () => {
    for (const bad of ['vat:', ':x', 'vat', ':']) {
      expect(parseBuildBlock({ code: 'BS-018', items: [bad] })).toEqual({ code: 'BS-018', items: [], partial: true });
      for (const l of ['ar', 'en'] as const) {
        const out = page({ ...fixtureUncoveredReview, buildBlock: { code: 'BS-018', items: [bad] } }, l);
        expect(out).toContain(labels[l]['bs.error.BS-018.some']);
        expect(out).not.toContain(messages[l].ownerApproval.buildBlock.itemsHeading);
      }
    }
    expect(parseBuildBlock({ code: 'BS-018', items: ['vat:vat.sa'] })).toEqual({ code: 'BS-018', items: ['vat:vat.sa'] });
  });
  it('a partial answer (items cut or unnameable) keeps the indicator and points to the gaps section, for zero and one named item', () => {
    for (const l of ['ar', 'en'] as const) {
      const notice = messages[l].ownerApproval.buildBlock.partial;
      expect(notice.length).toBeGreaterThan(10);
      // the notice must not promise the gaps section lists everything: it is a bounded preview with refs cut at 120 characters
      // (services/discovery/owner_approval/sections.py gaps_section); it sends the owner to the full gap report instead
      expect(notice).not.toMatch(l === 'en' ? /see all of them|to see them all/i : /لرؤيتها كاملة/);
      expect(notice).toContain(l === 'en' ? 'full gap report' : 'تقرير الفجوات الكامل');
      for (const items of [[], ['vat:vat.sa']]) {
        const out = page({ ...fixtureUncoveredReview, buildBlock: { code: 'BS-018', items, partial: true } }, l);
        expect(out).toContain(labels[l]['bs.error.BS-018.some']);   // never the singular sentence: one named item is not the whole list
        expect(out).toContain(notice);
        expect(out).not.toMatch(/\{item\}/);
        expect(out.includes(messages[l].ownerApproval.buildBlock.itemsHeading)).toBe(items.length > 0);
      }
      expect(page(fixtureUncoveredReview, l)).not.toContain(notice);   // a complete list shows no notice
    }
    expect(parseBuildBlock({ code: 'BS-018', items: ['vat:vat.sa'], partial: true })).toEqual({ code: 'BS-018', items: ['vat:vat.sa'], partial: true });
  });
  it('the gap kinds the gap list can name are all in the Arabic and English catalogues', () => {
    for (const k of ['compliance', 'component', 'entity', 'workflow', 'report', 'vat', 'payroll', 'wps', 'integration', 'platform', 'other']) {
      for (const l of ['ar', 'en'] as const) expect((messages[l].ownerApproval.gap.kind as Record<string, string>)[k]).toBeTruthy();
    }
  });
  it('does not crash on duplicate ids and never prints a catalogue entry that is not an error text', () => {
    const dup = page({ ...fixtureUncoveredReview, buildBlock: { code: 'BS-018', items: ['a:b', 'a:b'] } }, 'en');
    expect(dup.split('>a:b<').length - 1).toBe(1);
    for (const code of ['title', 'itemsHeading', 'some', '__proto__']) {
      const out = page({ ...fixtureUncoveredReview, buildBlock: { code, items: ['a:b'] } }, 'en');
      expect(out).toContain(messages.en.ownerApproval.ui.unknownLabel);
    }
  });
  it('parses the block fail-closed: allow-listed code, unique strings, at most 200', () => {
    expect(parseBuildBlock({ code: 'BS-018', items: ['a:b', 'a:b', 'c:d'] })).toEqual({ code: 'BS-018', items: ['a:b', 'c:d'] });
    for (const bad of [{ code: 'BS-018', items: 'a:b' }, { code: 'BS-018', items: [1] }, { code: 'BS-018', items: Array.from({ length: 201 }, (_, i) => `a:${i}`) }, null, 'x']) {
      const p = parseBuildBlock(bad as never);
      expect(p === undefined || (p.code === 'BS-018' && p.items.length === 0)).toBe(true);
    }
    expect(parseBuildBlock({ code: 'BS-018', items: ['a:b', 'bad id!'] })).toEqual({ code: 'BS-018', items: ['a:b'], partial: true });
    expect(parseBuildBlock({ code: 'title', items: [] })?.code).toBe('title');
  });
  it('is announced politely, not as an interrupting alert, on load', () => {
    expect(page(fixtureUncoveredReview, 'en')).toMatch(/role="status"[^>]*>(?:(?!role=).)*Not ready to go live/s);
  });
});

describe('a long gap ref (DSC-032 sends it shortened, marked `cut`)', () => {
  it('is never printed: each open item stays listed by its kind, in both languages', () => {
    const ref = 'x'.repeat(120);
    const view: ReviewModel = {
      ...fixtureReview,
      sections: fixtureReview.sections.map((s) =>
        s.id === 'gaps'
          ? { ...s, items: [{ kindKey: 'oa.gap.kind.report', status: 'uncovered', statusKey: 'oa.gap.status.uncovered', ref, cut: true },
                            { kindKey: 'oa.gap.kind.report', status: 'uncovered', statusKey: 'oa.gap.status.uncovered', ref: 'whole', cut: false }] }
          : s,
      ),
    };
    for (const l of ['ar', 'en'] as const) {
      const out = page(view, l);
      expect(out).not.toContain(ref);
      expect(out).not.toContain('>whole<');
      const rows = out.slice(out.indexOf('id="oa-gaps"'), out.indexOf('id="oa-simulation"'));
      expect(rows.split('<li').length - 1).toBe(2);
    }
  });
});

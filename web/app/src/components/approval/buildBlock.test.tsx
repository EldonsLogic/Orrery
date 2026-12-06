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

describe('blocked-item message (BS-018)', () => {
  it('shows the message, every uncovered item and the next step for the blocked fixture, in both languages', () => {
    expect(ITEMS.length).toBeGreaterThan(1);
    for (const l of ['ar', 'en'] as const) {
      const out = page(fixtureUncoveredReview, l);
      const t = messages[l].ownerApproval.buildBlock;
      expect(out).toContain(t.title);
      expect(out).toContain(t.itemsHeading);
      for (const id of ITEMS) expect(out).toContain(id);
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
    expect(one).toContain(sentence('en', '\u2068vat:vat.sa\u2069'));
  });
  it('renders a hostile id as plain text under the real code, isolated, once per list entry', () => {
    const hostile = '<img src=x onerror=alert(1)> {item}';
    for (const l of ['ar', 'en'] as const) {
      const out = page({ ...fixtureUncoveredReview, buildBlock: { code: 'BS-018', items: [hostile] } }, l);
      expect(out).not.toContain('<img');
      expect(out).toContain('&lt;img');
      expect(out).toContain('<bdi dir="ltr"');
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
    expect(parseBuildBlock({ code: 'title', items: [] })?.code).toBe('title');
  });
  it('is announced politely, not as an interrupting alert, on load', () => {
    expect(page(fixtureUncoveredReview, 'en')).toMatch(/role="status"[^>]*>(?:(?!role=).)*Not ready to go live/s);
  });
});

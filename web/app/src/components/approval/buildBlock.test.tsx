// WEB-052: the owner approval screen shows BPL-074's BS-018 message with the uncovered items and the next step.
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../../i18n';
import { fakePort, fixtureReview, fixtureUncoveredReview } from '../../approval/fixture';
import type { ReviewModel } from '../../approval/types';
import { OwnerApprovalView } from './OwnerApprovalView';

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
      // the next step is the second sentence of the owner message, verbatim from the Blueprint catalogue
      const next = labels[l]['bs.error.BS-018'].split(/[.:،]\s/).pop() ?? '';
      expect(next.length).toBeGreaterThan(10);
      expect(out).toContain(next.replace(/\.$/, ''));
    }
  });
  it('uses the same words as the build-state catalogue (no drift)', () => {
    for (const l of ['ar', 'en'] as const) {
      const shown = messages[l].ownerApproval.buildBlock['BS-018'].replace('{item}', 'X');
      expect(shown).toBe(sentence(l, 'X'));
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
});

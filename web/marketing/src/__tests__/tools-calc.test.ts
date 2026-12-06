import { describe, expect, it } from 'vitest';
import { divRound, isIncompleteDecimal, optionalReady, minorToDecimal, parseMinor, parseRateBp, parseWhole } from '../site/tools/money';
import { calcVat } from '../site/tools/vat';
import { calcEndOfService } from '../site/tools/eosb';
import { calcZakat } from '../site/tools/zakat';
import { assess, itemsFor, obligationFor, type ItemId } from '../site/tools/readiness';
import { VAT } from '../site/tools/rules';

const m = (s: string) => parseMinor(s)!;
const d = (x: bigint) => minorToDecimal(x);

describe('optional fields never read as zero while half-typed', () => {
  it('waits for an optional field that has text but no value', () => {
    expect(optionalReady('', null)).toBe(true); // empty means zero
    expect(optionalReady('  ', null)).toBe(true);
    expect(optionalReady('400000.', parseMinor('400000.'))).toBe(false); // trailing dot: no result yet
    expect(optionalReady('abc', parseMinor('abc'))).toBe(false);
    expect(optionalReady('400000', parseMinor('400000'))).toBe(true);
    expect(optionalReady('5.', parseWhole('5.', 100))).toBe(false);
  });
});

describe('money parsing and rounding', () => {
  it('parses plain, grouped and Arabic-digit amounts', () => {
    expect(m('1000')).toBe(100000n);
    expect(m('1,234.5')).toBe(123450n);
    expect(m('١٢٣٤٫٥٦')).toBe(123456n);
    expect(m('۱۰۰')).toBe(10000n);
  });
  it('refuses bad input', () => {
    for (const bad of ['', '-5', '1.234', 'abc', '1e5', '1.', '.5', '9999999999999999']) expect(parseMinor(bad), bad).toBeNull();
    expect(parseMinor('1000000000001')).toBeNull();
  });
  it('stops at the upper bound without a crash (1e12 and above is refused)', () => {
    expect(parseMinor('1000000000000.01')).toBeNull();
    expect(parseMinor('1000000000000.99')).toBeNull();
    expect(parseMinor('1000000000000')).toBe(100000000000000n);
    expect(() => calcVat(parseMinor('1000000000000')!, 1500, 'add')).not.toThrow();
  });
  it('accepts commas only as proper thousands groups', () => {
    for (const bad of ['2,5', '1234,56', '1,23', '12,3456', ',5', '1,,000', '1,234,56', '1,2345.00', '1,000.5,0']) expect(parseMinor(bad), bad).toBeNull();
    expect(parseRateBp('2,5')).toBeNull();
    expect(parseWhole('1,5')).toBeNull();
    expect(parseWhole('1,000')).toBe(1000);
    expect(m('1,234,567.89')).toBe(123456789n);
    expect(m('١٬٢٣٤٫٥')).toBe(123450n);
  });
  it('treats a trailing decimal point as an unfinished number, not a wrong one', () => {
    for (const s of ['1.', '12.', '١٢٫', ' 5. ']) expect(isIncompleteDecimal(s), s).toBe(true);
    for (const s of ['', '.', '.5', '1.5', '1..', 'a.', '1,.']) expect(isIncompleteDecimal(s), s).toBe(false);
    expect(parseMinor('1.')).toBeNull(); // still not a value
  });
  it('parses rates and whole numbers', () => {
    expect(parseRateBp('15')).toBe(1500);
    expect(parseRateBp('٥')).toBe(500);
    expect(parseRateBp('7.5')).toBe(750);
    expect(parseRateBp('100')).toBe(10000);
    expect(parseRateBp('100.01')).toBeNull();
    expect(parseWhole('36')).toBe(36);
    expect(parseWhole('3.5')).toBeNull();
  });
  it('rounds half up', () => {
    expect(divRound(5n, 10n)).toBe(1n);
    expect(divRound(4n, 10n)).toBe(0n);
    expect(divRound(15n, 10n)).toBe(2n);
    expect(() => divRound(1n, 0n)).toThrow();
  });
  it('formats minor units', () => {
    expect(d(5n)).toBe('0.05');
    expect(d(123456n)).toBe('1234.56');
  });
});

describe('VAT', () => {
  it('adds VAT', () => {
    const r = calcVat(m('1000'), VAT.SA.rateBp, 'add');
    expect([d(r.netMinor), d(r.vatMinor), d(r.grossMinor)]).toEqual(['1000.00', '150.00', '1150.00']);
  });
  it('removes VAT', () => {
    const r = calcVat(m('1150'), 1500, 'remove');
    expect([d(r.netMinor), d(r.vatMinor), d(r.grossMinor)]).toEqual(['1000.00', '150.00', '1150.00']);
  });
  it('uses the UAE rate and keeps net + vat = gross after rounding', () => {
    const r = calcVat(m('100'), VAT.AE.rateBp, 'remove');
    expect([d(r.netMinor), d(r.vatMinor)]).toEqual(['95.24', '4.76']);
    for (const amount of ['0.01', '0.10', '19.99', '123456.78']) {
      for (const mode of ['add', 'remove'] as const) {
        const x = calcVat(m(amount), 1500, mode);
        expect(x.netMinor + x.vatMinor).toBe(x.grossMinor);
      }
    }
  });
  it('rounds the half minor unit up', () => {
    expect(calcVat(m('0.10'), 500, 'add').vatMinor).toBe(1n);
  });
  it('handles zero rate, zero amount and rejects bad input', () => {
    expect(calcVat(m('50'), 0, 'add').vatMinor).toBe(0n);
    expect(calcVat(0n, 1500, 'remove').grossMinor).toBe(0n);
    expect(() => calcVat(-1n, 1500, 'add')).toThrow();
    expect(() => calcVat(1n, 10001, 'add')).toThrow();
    expect(() => calcVat(1n, 1.5, 'add')).toThrow();
  });
  it('is exact for very large amounts', () => {
    expect(d(calcVat(m('999999999999.99'), 1500, 'add').vatMinor)).toBe('150000000000.00');
  });
});

describe('end of service', () => {
  const ok = (r: ReturnType<typeof calcEndOfService>) => (r.status === 'ok' ? { amount: d(r.amountMinor), capped: r.capped } : r.status);
  it('UAE: nothing under one year', () => {
    expect(calcEndOfService('AE', m('10000'), 11)).toEqual({ status: 'not_eligible' });
  });
  it('UAE: 21 days a year for the first five years', () => {
    expect(ok(calcEndOfService('AE', m('10000'), 12))).toEqual({ amount: '7000.00', capped: false });
    expect(ok(calcEndOfService('AE', m('10000'), 18))).toEqual({ amount: '10500.00', capped: false });
    expect(ok(calcEndOfService('AE', m('10000'), 60))).toEqual({ amount: '35000.00', capped: false });
  });
  it('UAE: 30 days a year after five years', () => {
    expect(ok(calcEndOfService('AE', m('10000'), 72))).toEqual({ amount: '45000.00', capped: false });
  });
  it('UAE: capped at two years of wage', () => {
    expect(ok(calcEndOfService('AE', m('10000'), 600))).toEqual({ amount: '240000.00', capped: true });
  });
  it('Saudi Arabia: half a month a year for five years, a month after', () => {
    expect(ok(calcEndOfService('SA', m('12000'), 12))).toEqual({ amount: '6000.00', capped: false });
    expect(ok(calcEndOfService('SA', m('12000'), 60))).toEqual({ amount: '30000.00', capped: false });
    expect(ok(calcEndOfService('SA', m('12000'), 72))).toEqual({ amount: '42000.00', capped: false });
    expect(ok(calcEndOfService('SA', m('12000'), 0))).toEqual({ amount: '0.00', capped: false });
  });
  it('Saudi Arabia: resignation is not computed', () => {
    expect(calcEndOfService('SA', m('12000'), 72, 'resignation')).toEqual({ status: 'not_supported' });
  });
  it('rejects bad input', () => {
    expect(() => calcEndOfService('AE', -1n, 12)).toThrow();
    expect(() => calcEndOfService('SA', 1n, 1.5)).toThrow();
  });
});

describe('zakat estimate', () => {
  const z = (equity: string, deductions: string, profit: string, shareBp = 10000, financing = '0') =>
    calcZakat({ equityMinor: m(equity), financingMinor: m(financing), deductionsMinor: m(deductions), adjustedProfitMinor: m(profit), ownerShareBp: shareBp });
  it('takes 2.5% of additions plus profit less deductions', () => {
    const r = z('1000000', '400000', '100000');
    expect([d(r.baseMinor), d(r.zakatMinor), r.floorApplied]).toEqual(['700000.00', '17500.00', false]);
  });
  it('scales the rate by 365/354 for a Gregorian year', () => {
    const r = calcZakat({ equityMinor: m('1000000'), financingMinor: 0n, deductionsMinor: m('400000'), adjustedProfitMinor: m('100000'), ownerShareBp: 10000, yearBasis: 'gregorian' });
    expect(d(r.zakatMinor)).toBe('18043.79'); // 700000 x 2.5% x 365/354
    expect(d(calcZakat({ equityMinor: m('1000000'), financingMinor: 0n, deductionsMinor: m('400000'), adjustedProfitMinor: m('100000'), ownerShareBp: 10000, yearBasis: 'hijri' }).zakatMinor)).toBe('17500.00');
  });
  it('never lets the base fall below adjusted net profit', () => {
    const r = z('0', '500000', '100000');
    expect([d(r.baseMinor), d(r.zakatMinor), r.floorApplied]).toEqual(['100000.00', '2500.00', true]);
  });
  it('applies the Saudi and GCC owners share', () => {
    expect(d(z('1000000', '400000', '100000', 6000).zakatMinor)).toBe('10500.00');
    expect(z('1000000', '0', '0', 0).zakatMinor).toBe(0n);
  });
  it('counts long-term financing only up to the deductions (Articles 23(2) and 25(4))', () => {
    const r = z('1000000', '1000000', '100000', 10000, '5000000');
    expect([d(r.baseMinor), d(r.zakatMinor)]).toEqual(['1100000.00', '27500.00']);
    const small = z('1000000', '1000000', '100000', 10000, '300000'); // below the deductions: added in full
    expect(d(small.baseMinor)).toBe('400000.00');
    expect(d(z('0', '1000000', '0', 10000, '5000000').baseMinor)).toBe('0.00'); // financing capped at the deductions, so nothing is left
  });
  it('rejects bad input', () => {
    expect(() => calcZakat({ equityMinor: 0n, financingMinor: -1n, deductionsMinor: 0n, adjustedProfitMinor: 0n, ownerShareBp: 0 })).toThrow();
    expect(() => z('1', '1', '1', 10001)).toThrow();
    expect(() => calcZakat({ equityMinor: -1n, financingMinor: 0n, deductionsMinor: 0n, adjustedProfitMinor: 0n, ownerShareBp: 0 })).toThrow();
  });
});

describe('e-invoicing readiness', () => {
  const today = '2026-12-03';
  it('Saudi Arabia: wave by revenue band', () => {
    // Above the Wave 24 line larger firms were in earlier waves: no Wave 24 date is shown.
    expect(obligationFor('SA', m('500000'), today)).toEqual({ applicability: 'earlier_waves', milestones: [] });
    const mid = obligationFor('SA', m('200000'), today);
    expect(mid.milestones).toMatchObject([{ id: 'wave25', date: '2027-02-01', state: 'upcoming', daysAway: 60 }]);
    expect(obligationFor('SA', m('375000'), today).milestones[0].id).toBe('wave25'); // threshold is "above"
    expect(obligationFor('SA', m('375000.01'), today).applicability).toBe('earlier_waves');
    expect(obligationFor('SA', m('187500'), today).applicability).toBe('band_not_listed');
    expect(obligationFor('SA', null, today)).toEqual({ applicability: 'dated', milestones: [] });
  });
  it('UAE: dates by the AED 50 million line', () => {
    const large = obligationFor('AE', m('50000000'), today);
    expect(large.milestones).toMatchObject([{ id: 'appointLarge', state: 'passed', daysAway: -34 }, { id: 'implementLarge', state: 'upcoming', daysAway: 29 }]);
    const small = obligationFor('AE', m('49999999.99'), today);
    expect(small.milestones.map((x) => x.date)).toEqual(['2027-03-31', '2027-07-01']);
  });
  it('Egypt is in force and Qatar has no published mandate', () => {
    expect(obligationFor('EG', null, today)).toMatchObject({ applicability: 'in_force', milestones: [{ date: '2022-12-15', state: 'passed' }] });
    expect(obligationFor('QA', null, today)).toEqual({ applicability: 'none_published', milestones: [] });
  });
  it('flags a milestone that falls today', () => {
    expect(obligationFor('AE', m('1'), '2027-07-01').milestones[1].state).toBe('today');
  });
  it('scores the checklist', () => {
    const none = assess('SA', null, new Set<ItemId>(), today);
    expect([none.percent, none.band, none.total]).toEqual([0, 'early', 6]);
    const half = assess('SA', null, new Set<ItemId>(['taxIds', 'numbering', 'structured']), today);
    expect([half.percent, half.band]).toEqual([50, 'partway']);
    const all = assess('AE', null, new Set(itemsFor('AE')), today);
    expect([all.percent, all.band]).toEqual([100, 'ready']);
    // Ready only when no step is missing (5 of 6 is 83%, Qatar 4 of 5 is 80%)
    const five = assess('SA', null, new Set<ItemId>(['taxIds', 'numbering', 'structured', 'provider', 'owner']), today);
    expect([five.percent, five.band]).toEqual([83, 'partway']);
    const qa4 = assess('QA', null, new Set<ItemId>(['taxIds', 'numbering', 'structured', 'owner']), today);
    expect([qa4.percent, qa4.band]).toEqual([80, 'partway']);
    expect(itemsFor('QA')).not.toContain('provider');
    // an id that is not on the country's list never counts
    expect(assess('QA', null, new Set<ItemId>(['provider']), today).checked).toBe(0);
  });
});

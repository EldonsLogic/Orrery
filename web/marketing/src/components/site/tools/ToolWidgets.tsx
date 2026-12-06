'use client';

import { useEffect, useMemo, useState } from 'react';
import type { Locale } from '../../../i18n';
import type { EosbCopy, ReadinessCopy, VatCopy, ZakatCopy, CommonCopy } from '../../../site/tools/copy';
import { calcEndOfService, type EosbReason } from '../../../site/tools/eosb';
import { formatMinor, isIncompleteDecimal, optionalReady, parseMinor, parseRateBp, parseWhole } from '../../../site/tools/money';
import { assess, itemsFor, type DatedMilestone, type ItemId, type ReadinessCountry } from '../../../site/tools/readiness';
import { calcVat, type VatMode } from '../../../site/tools/vat';
import { calcZakat, type YearBasis } from '../../../site/tools/zakat';
import { VAT } from '../../../site/tools/rules';
import { Choice, NumberField, Result, Rows } from './fields';

type Err = string | null;
const check = <T,>(raw: string, parse: (s: string) => T | null, msg: string): { value: T | null; error: Err } =>
  raw.trim() === '' || isIncompleteDecimal(raw) ? { value: null, error: null } : // empty or a number still being typed ("1."): no error yet
   (() => { const v = parse(raw); return v === null ? { value: null, error: msg } : { value: v, error: null }; })();

const optionalOk = (raw: string, v: { value: unknown; error: Err }) => optionalReady(raw, v.value);

export function VatWidget({ copy, common }: { copy: VatCopy; common: CommonCopy }) {
  const [mode, setMode] = useState<VatMode>('add');
  const [country, setCountry] = useState<'SA' | 'AE' | 'custom'>('SA');
  const [amount, setAmount] = useState('');
  const [rate, setRate] = useState('');
  const a = check(amount, parseMinor, common.invalidAmount);
  const r = check(rate, parseRateBp, common.invalidRate);
  const rateBp = country === 'custom' ? r.value : VAT[country].rateBp;
  const res = a.value !== null && rateBp !== null ? calcVat(a.value, rateBp, mode) : null;
  const code = country === 'custom' ? '' : ` ${common.currencies[country]}`;
  const pct = (bp: number) => `${bp / 100}%`;
  return (
    <div className="t-grid">
      <form className="t-card" onSubmit={(e) => e.preventDefault()} noValidate aria-label={common.inputsTitle}>
        <Choice name="vat-mode" legend={copy.modeLabel} value={mode} onChange={setMode} options={[{ value: 'add', label: copy.modes.add }, { value: 'remove', label: copy.modes.remove }]} />
        <Choice name="vat-country" legend={copy.countryLabel} value={country} onChange={setCountry} options={[
          { value: 'SA', label: `${copy.countries.SA} (${pct(VAT.SA.rateBp)})` }, { value: 'AE', label: `${copy.countries.AE} (${pct(VAT.AE.rateBp)})` }, { value: 'custom', label: copy.countries.custom },
        ]} />
        {country === 'custom' && <NumberField id="vat-rate" label={copy.rateLabel} hint={copy.customHint} value={rate} onChange={setRate} error={r.error} required requiredLabel={common.requiredLabel} />}
        <NumberField id="vat-amount" label={mode === 'add' ? copy.amountLabelAdd : copy.amountLabelRemove} value={amount} onChange={setAmount} error={a.error} required requiredLabel={common.requiredLabel} />
        <button type="button" className="s-btn s-btn-secondary" onClick={() => { setAmount(''); setRate(''); }}>{common.reset}</button>
      </form>
      <Result title={common.resultTitle}>
        {res ? <Rows rows={[
          { label: copy.net, value: formatMinor(res.netMinor) + code }, { label: copy.vat, value: formatMinor(res.vatMinor) + code },
          { label: copy.gross, value: formatMinor(res.grossMinor) + code, total: true },
        ]} /> : <p className="t-empty">{common.calculate}</p>}
      </Result>
    </div>
  );
}

export function EosbWidget({ copy, common }: { copy: EosbCopy; common: CommonCopy }) {
  const [country, setCountry] = useState<'AE' | 'SA'>('AE');
  const [reason, setReason] = useState<EosbReason>('termination');
  const [wage, setWage] = useState('');
  const [years, setYears] = useState('');
  const [months, setMonths] = useState('');
  const w = check(wage, parseMinor, common.invalidAmount);
  const y = check(years, (s) => parseWhole(s, 100), common.invalidWhole);
  const mo = check(months, (s) => parseWhole(s, 1200), common.invalidWhole);
  const hasService = years.trim() !== '' || months.trim() !== '';
  const totalMonths = (y.value ?? 0) * 12 + (mo.value ?? 0);
  const ready = w.value !== null && hasService && optionalOk(years, y) && optionalOk(months, mo);
  const res = ready ? calcEndOfService(country, w.value!, totalMonths, country === 'SA' ? reason : 'termination') : null;
  const code = common.currencies[country];
  return (
    <div className="t-grid">
      <form className="t-card" onSubmit={(e) => e.preventDefault()} noValidate aria-label={common.inputsTitle}>
        <Choice name="eosb-country" legend={copy.countryLabel} value={country} onChange={setCountry} options={[{ value: 'AE', label: copy.countries.AE }, { value: 'SA', label: copy.countries.SA }]} />
        <NumberField id="eosb-wage" label={`${copy.wageLabel[country]} (${code})`} hint={copy.wageHint[country]} value={wage} onChange={setWage} error={w.error} required requiredLabel={common.requiredLabel} />
        <div className="t-pair">
          <NumberField id="eosb-years" label={copy.yearsLabel} value={years} onChange={setYears} error={y.error} />
          <NumberField id="eosb-months" label={copy.monthsLabel} value={months} onChange={setMonths} error={mo.error} />
        </div>
        {country === 'SA' && <Choice name="eosb-reason" legend={copy.reasonLabel} value={reason} onChange={setReason} options={[{ value: 'termination', label: copy.reasons.termination }, { value: 'resignation', label: copy.reasons.resignation }]} />}
        <button type="button" className="s-btn s-btn-secondary" onClick={() => { setWage(''); setYears(''); setMonths(''); }}>{common.reset}</button>
      </form>
      <Result title={common.resultTitle}>
        {!res && <p className="t-empty">{common.calculate}</p>}
        {res?.status === 'ok' && (<>
          <Rows rows={[{ label: copy.service, value: copy.serviceValue.replace('{n}', String(totalMonths)) }, { label: copy.amount, value: `${formatMinor(res.amountMinor)} ${code}`, total: true }]} />
          {res.capped && <p className="t-note">{copy.capped}</p>}
        </>)}
        {res?.status === 'not_eligible' && <p className="t-note">{copy.notEligible}</p>}
        {res?.status === 'not_supported' && <p className="t-note">{copy.notSupported}</p>}
      </Result>
    </div>
  );
}

export function ZakatWidget({ copy, common }: { copy: ZakatCopy; common: CommonCopy }) {
  const [equity, setEquity] = useState('');
  const [fin, setFin] = useState('');
  const [ded, setDed] = useState('');
  const [profit, setProfit] = useState('');
  const [share, setShare] = useState('100');
  const [basis, setBasis] = useState<YearBasis>('hijri');
  const e = check(equity, parseMinor, common.invalidAmount);
  const f = check(fin, parseMinor, common.invalidAmount);
  const d = check(ded, parseMinor, common.invalidAmount);
  const p = check(profit, parseMinor, common.invalidAmount);
  const s = check(share, parseRateBp, common.invalidRate);
  const cur = common.currencies.SA;
  // An invalid or half-typed optional entry ("400000.") must not read as zero: it would show a different figure with no
  // message. Only an empty optional field means zero; otherwise no result until it parses.
  const res = useMemo(() => (e.value !== null && p.value !== null && s.value !== null && optionalOk(fin, f) && optionalOk(ded, d)
    ? calcZakat({ equityMinor: e.value, financingMinor: f.value ?? 0n, deductionsMinor: d.value ?? 0n, adjustedProfitMinor: p.value, ownerShareBp: s.value, yearBasis: basis }) : null),
  [e.value, f.value, f.error, fin, d.value, d.error, ded, p.value, s.value, basis]);
  const req = { required: true, requiredLabel: common.requiredLabel };
  return (
    <div className="t-grid">
      <form className="t-card" onSubmit={(ev) => ev.preventDefault()} noValidate aria-label={common.inputsTitle}>
        <NumberField id="z-equity" label={`${copy.equityLabel} (${cur})`} hint={copy.equityHint} value={equity} onChange={setEquity} error={e.error} {...req} />
        <NumberField id="z-fin" label={`${copy.financingLabel} (${cur})`} hint={copy.financingHint} value={fin} onChange={setFin} error={f.error} optional optionalLabel={common.optional} />
        <NumberField id="z-ded" label={`${copy.deductionsLabel} (${cur})`} hint={copy.deductionsHint} value={ded} onChange={setDed} error={d.error} optional optionalLabel={common.optional} />
        <NumberField id="z-profit" label={`${copy.profitLabel} (${cur})`} hint={copy.profitHint} value={profit} onChange={setProfit} error={p.error} {...req} />
        <NumberField id="z-share" label={copy.shareLabel} hint={copy.shareHint} value={share} onChange={setShare} error={s.error} {...req} />
        <Choice name="z-year" legend={copy.yearLabel} value={basis} onChange={setBasis} options={[{ value: 'hijri', label: copy.years.hijri }, { value: 'gregorian', label: copy.years.gregorian }]} />
        <button type="button" className="s-btn s-btn-secondary" onClick={() => { setEquity(''); setFin(''); setDed(''); setProfit(''); setShare('100'); setBasis('hijri'); }}>{common.reset}</button>
      </form>
      <Result title={common.resultTitle}>
        {res ? (<>
          <Rows rows={[
            { label: copy.base, value: `${formatMinor(res.baseMinor)} ${cur}` }, { label: copy.zakatable, value: `${formatMinor(res.zakatableMinor)} ${cur}` },
            { label: copy.zakat, value: `${formatMinor(res.zakatMinor)} ${cur}`, total: true },
          ]} />
          {res.floorApplied && <p className="t-note">{copy.floorApplied}</p>}
        </>) : <p className="t-empty">{common.calculate}</p>}
      </Result>
    </div>
  );
}

const localToday = () => { const n = new Date(); return `${n.getFullYear()}-${String(n.getMonth() + 1).padStart(2, '0')}-${String(n.getDate()).padStart(2, '0')}`; };
export const fmtDate = (locale: Locale, iso: string) =>
  new Intl.DateTimeFormat(locale === 'ar' ? 'ar-u-nu-latn-ca-gregory' : 'en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' }).format(new Date(`${iso}T00:00:00Z`));

export function ReadinessWidget({ copy, common, locale }: { copy: ReadinessCopy; common: CommonCopy; locale: Locale }) {
  const [country, setCountry] = useState<ReadinessCountry>('SA');
  const [revenue, setRevenue] = useState('');
  const [done, setDone] = useState<ReadonlySet<ItemId>>(new Set());
  const [today, setToday] = useState<string | null>(null);
  useEffect(() => setToday(localToday()), []);
  const rev = check(revenue, parseMinor, common.invalidAmount);
  const r = today ? assess(country, rev.value, done, today) : null;
  const items = itemsFor(country);
  const toggle = (id: ItemId) => setDone((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const label = (id: ItemId) => (id === 'provider' ? copy.items.provider[country as 'SA' | 'AE' | 'EG'] : copy.items[id]);
  const needsRevenue = country === 'SA' || country === 'AE';
  const stateText = (m: DatedMilestone) => copy.states[m.state].replace('{n}', String(Math.abs(m.daysAway)));
  return (
    <div className="t-grid">
      <form className="t-card" onSubmit={(e) => e.preventDefault()} noValidate aria-label={common.inputsTitle}>
        <Choice name="rd-country" legend={copy.countryLabel} value={country} onChange={setCountry} options={(['SA', 'AE', 'EG', 'QA'] as const).map((c) => ({ value: c, label: copy.countries[c] }))} />
        {needsRevenue && <NumberField id="rd-rev" label={copy.revenueLabel[country as 'SA' | 'AE']} hint={copy.revenueHint} value={revenue} onChange={setRevenue} error={rev.error} required requiredLabel={common.requiredLabel} />}
        <fieldset className="t-field t-choice">
          <legend className="t-label">{copy.checklistTitle}</legend>
          <div className="t-checks">
            {items.map((id) => (
              <label key={id} className="t-check">
                <input type="checkbox" checked={done.has(id)} onChange={() => toggle(id)} />
                <span>{label(id)}</span>
              </label>
            ))}
          </div>
        </fieldset>
      </form>
      <Result title={common.resultTitle}>
        {r && (<>
          <Rows rows={[{ label: copy.scoreLabel, value: copy.scoreValue.replace('{done}', String(r.checked)).replace('{total}', String(r.total)).replace('{percent}', String(r.percent)), total: true }]} />
          <div className="t-meter" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={r.percent} aria-label={copy.scoreLabel}><span style={{ inlineSize: `${r.percent}%` }} /></div>
          <p className="t-note">{copy.bands[r.band]}</p>
          <h3 className="t-sub">{copy.datesTitle}</h3>
          {needsRevenue && r.obligation.milestones.length === 0 && r.obligation.applicability === 'dated' && <p className="t-empty">{copy.needRevenue}</p>}
          {r.obligation.applicability !== 'dated' && <p className="t-note">{copy.applicability[r.obligation.applicability]}</p>}
          {r.obligation.milestones.length > 0 && (
            <ul className="t-dates">
              {r.obligation.milestones.map((m) => (
                <li key={m.id} data-state={m.state}>
                  <span className="t-date-kind">{m.kind === 'integrate' ? copy.kinds.integrate : copy.kinds[m.kind]}</span>
                  <strong>{fmtDate(locale, m.date)}</strong>
                  <span className="t-date-state">{stateText(m)}</span>
                </li>
              ))}
            </ul>
          )}
          {country === 'SA' && <p className="t-hint">{copy.noteSA}</p>}
          {country === 'AE' && <p className="t-hint">{copy.noteAE}</p>}
          <p className="t-hint">{copy.todayNote}</p>
        </>)}
      </Result>
    </div>
  );
}

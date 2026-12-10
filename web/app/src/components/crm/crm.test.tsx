import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import type { ReactElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import { describe, expect, it } from 'vitest';
import ar from '../../../messages/ar.json';
import en from '../../../messages/en.json';
import contract from '../../../../../contracts/examples/blueprint-modules-minimal.json';
import { crm, inStage, leads, maySee, openStages, opportunities, pipelineTotals, stageTotals } from './fixture';
import { LeadList, LeadRecord, OpportunityRecord, Pipeline } from './CrmViews';

const render = (locale: 'ar' | 'en', el: ReactElement) =>
  renderToStaticMarkup(
    <NextIntlClientProvider locale={locale} messages={{ crm: locale === 'ar' ? ar.crm : en.crm }} timeZone="UTC" onError={(e) => { throw e; }}>
      {el}
    </NextIntlClientProvider>,
  );
const entries = (o: unknown, p = ''): Array<[string, string]> =>
  Object.entries(o as Record<string, unknown>).flatMap(([k, v]) =>
    typeof v === 'object' && v !== null ? entries(v, `${p}${k}.`) : [[`${p}${k}`, String(v)] as [string, string]],
  );
const column = (html: string, id: string) => html.split(`data-stage="${id}"`)[1]?.split('data-stage=')[0] ?? '';
// Fixture amounts are decimal strings with two places; compare in whole minor units.
const minor = (s: string) => BigInt(s.replace('.', ''));
const sum = (xs: string[]) => xs.reduce((a, x) => a + minor(x), 0n);

describe('crm fixture follows the BPL-052 contract', () => {
  const m = contract.modules.crm;
  it('mirrors the example pipeline, sources, lost reasons, activity types and roles', () => {
    expect(crm.stages).toEqual(m.pipeline.stages);
    expect(crm.leadSources).toEqual(m.leadSources);
    expect(crm.lostReasons).toEqual(m.lostReasons);
    expect(crm.activityTypes).toEqual(m.activityTypes);
    expect(crm.roles).toEqual(m.roles);
  });
  it('references only declared stages, sources and reasons', () => {
    for (const o of opportunities) {
      const stage = crm.stages.find((s) => s.id === o.stageId);
      expect(stage).toBeDefined();
      expect(Boolean(o.lostReasonId)).toBe(stage?.kind === 'lost');
      if (o.lostReasonId) expect(crm.lostReasons.map((r) => r.id)).toContain(o.lostReasonId);
      // Quotation and Replied exist only inside the open part of the pipeline.
      if (stage?.kind !== 'open') expect(o.state).toBeUndefined();
    }
    for (const l of leads) expect(crm.leadSources.map((s) => s.id)).toContain(l.sourceId);
  });
  it('ships totals that agree with the records (the screens never add money)', () => {
    for (const s of openStages) expect(minor(stageTotals[s.id])).toBe(sum(inStage(s.id).map((o) => o.value)));
    const open = openStages.flatMap((s) => inStage(s.id).map((o) => ({ value: o.value, pct: BigInt(s.probabilityPercent) })));
    expect(minor(pipelineTotals.value)).toBe(sum(open.map((o) => o.value)));
    expect(minor(pipelineTotals.weighted) * 100n).toBe(open.reduce((a, o) => a + minor(o.value) * o.pct, 0n));
  });
  it('lets only the module roles in', () => {
    expect(maySee(['owner'])).toBe(true);
    expect(maySee(['sales_rep'])).toBe(true);
    expect(maySee(['accountant'])).toBe(false);
    expect(maySee([])).toBe(false);
  });
});

describe.each(['en', 'ar'] as const)('crm screens (%s)', (locale) => {
  const t = (locale === 'ar' ? ar : en).crm;
  const open = opportunities.find((o) => o.state === 'quotation')!;
  const lost = opportunities.find((o) => o.lostReasonId)!;
  const lead = leads[0];

  it('shows one column per open stage and never a won or lost column', () => {
    const out = render(locale, <Pipeline allowed rows={opportunities} />);
    for (const s of crm.stages) expect(out.includes(`data-stage="${s.id}"`)).toBe(s.kind === 'open');
    for (const s of openStages) {
      expect(column(out, s.id)).toContain(s.labels[locale]);
      for (const o of inStage(s.id)) expect(column(out, s.id)).toMatch(new RegExp(`href="/crm/opportunities/${o.id}/?"`));
    }
    expect(out).toContain(t.outcomes.title);
    expect(out).toContain(crm.lostReasons[0].labels[locale]);
  });
  it('lists leads with their source and a link to each record', () => {
    const out = render(locale, <LeadList allowed rows={leads} />);
    for (const l of leads) {
      expect(out).toMatch(new RegExp(`href="/crm/leads/${l.id}/?"`));
      expect(out).toContain(`<bdi>${l.name}</bdi>`);
    }
    expect(out).toContain(crm.leadSources[0].labels[locale]);
  });
  it('shows a lead record with contact and activities', () => {
    const out = render(locale, <LeadRecord allowed id={lead.id} />);
    expect(out).toContain(`<bdi>${lead.name}</bdi>`);
    expect(out).toContain(`<bdi dir="ltr">${lead.mobile}</bdi>`);
    expect(out).toContain(t.activities.title);
  });
  it('shows record state apart from the stage, and the lost reason on a lost opportunity', () => {
    const quoted = render(locale, <OpportunityRecord allowed id={open.id} />);
    expect(quoted).toContain(t.state.quotation);
    expect(quoted).toContain(crm.stages.find((s) => s.id === open.stageId)!.labels[locale]);
    expect(quoted).not.toContain(t.fields.lostReason);
    expect(render(locale, <OpportunityRecord allowed id={lost.id} />)).toContain(t.fields.lostReason);
  });
  it('offers no write control on any screen', () => {
    for (const el of [<Pipeline allowed rows={opportunities} />, <LeadList allowed rows={leads} />, <LeadRecord allowed id={lead.id} />, <OpportunityRecord allowed id={open.id} />]) {
      expect(render(locale, el)).not.toMatch(/<(button|input|select|textarea|form)\b|draggable="true"/);
    }
  });
  it('shows the denied message and no data when not allowed', () => {
    for (const el of [<Pipeline allowed={false} rows={opportunities} />, <LeadList allowed={false} rows={leads} />, <LeadRecord allowed={false} id={lead.id} />, <OpportunityRecord allowed={false} id={open.id} />]) {
      const out = render(locale, el);
      expect(out).toContain(t.denied);
      expect(out).not.toContain(lead.name);
      expect(out).not.toContain(open.title);
    }
  });
  it('shows empty states', () => {
    expect(render(locale, <Pipeline allowed rows={[]} />)).toContain(t.pipeline.empty);
    expect(render(locale, <LeadList allowed rows={[]} />)).toContain(t.leads.empty);
  });
});

describe('crm i18n, tokens and names', () => {
  const dir = __dirname;
  const files = readdirSync(dir).filter((f) => !f.includes('.test.'));
  const all = files.map((f) => readFileSync(join(dir, f), 'utf8')).join('\n');
  it('has matching keys and placeholders, and Arabic text in Arabic', () => {
    const e = new Map(entries(en.crm));
    const a = new Map(entries(ar.crm));
    expect([...a.keys()].sort()).toEqual([...e.keys()].sort());
    const ph = (s: string) => (s.match(/\{\w+\}/g) ?? []).sort().join();
    for (const [k, v] of a) {
      expect(ph(v)).toBe(ph(e.get(k)!));
      expect(v).toMatch(/[؀-ۿ]/);
    }
  });
  it('uses tokens only', () => {
    for (const f of files.filter((x) => x.endsWith('.css'))) {
      expect(readFileSync(join(dir, f), 'utf8')).not.toMatch(/#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(/);
    }
  });
  it('shows no engine name', () => {
    for (const n of ['fra' + 'ppe', 'erp' + 'next']) expect((all + JSON.stringify([en.crm, ar.crm])).toLowerCase()).not.toContain(n);
  });
});

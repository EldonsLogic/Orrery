import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import type { ReactElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import { describe, expect, it } from 'vitest';
import ar from '../../../messages/ar.json';
import en from '../../../messages/en.json';
import contract from '../../../../../contracts/examples/blueprint-modules-minimal.json';
import { crm, hiddenFor, inStage, leads, maySee, openStages, opportunities, sampleFor, totalsOf } from './fixture';
import { LeadList, LeadRecord, OpportunityRecord, Pipeline } from './CrmViews';
import { readPlan } from '../../access/plan';
import { samplePlan } from '../../access/sample';
import { SideNav } from '../shell/SideNav';
import { fixtureSession } from '../../lib/session';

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
const asOwner = hiddenFor('lead', ['owner']);
const oppAsOwner = hiddenFor('opportunity', ['owner']);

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
  it('totals exactly the rows it is given, open stages only', () => {
    expect(totalsOf(opportunities)).toEqual({ value: '176500.00', weighted: '71550.00', stages: { qualify: '60500.00', proposal: '86000.00', negotiation: '30000.00' } });
    const scoped = opportunities.filter((o) => o.id === 'opp-2' || o.id === 'opp-5');
    expect(totalsOf(scoped)).toEqual({ value: '12500.00', weighted: '1250.00', stages: { qualify: '12500.00', proposal: '0.00', negotiation: '0.00' } });
  });
  it('hides the mobile number from a sales rep, and from anyone also holding that role', () => {
    for (const entity of ['lead', 'opportunity'] as const) {
      expect(hiddenFor(entity, ['owner']).has('mobile')).toBe(false);
      expect(hiddenFor(entity, ['sales_rep']).has('mobile')).toBe(true);
      expect(hiddenFor(entity, ['owner', 'sales_rep']).has('mobile')).toBe(true);
    }
  });
  it('lets only the module roles in', () => {
    expect(maySee(['owner'])).toBe(true);
    expect(maySee(['sales_rep'])).toBe(true);
    expect(maySee(['accountant'])).toBe(false);
    expect(maySee([])).toBe(false);
  });
});

/** Text matched as written inside a regular expression. */
const literal = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const css = () => readFileSync(join(__dirname, 'Crm.module.css'), 'utf8');
const containerRules = (below: string, source = css()) => source.split(`@container (width < ${below}) {`).slice(1).map((block) => block.split('\n}')[0]).join('\n');

describe('crm layout rules', () => {
  it('reads every block at the same width', () => {
    const two = '@container (width < 36rem) {\n  .a {}\n}\n.x {}\n@container (width < 36rem) {\n  .b {}\n}\n';
    expect(containerRules('36rem', two)).toContain('.a {}');
    expect(containerRules('36rem', two)).toContain('.b {}');
    expect(containerRules('36rem', two)).not.toContain('.x {}');
  });
  it('wraps a fitted table up to the width the won and lost table needs', () => {
    expect(containerRules('48rem')).toMatch(/\.fit :is\(th, td\) \{[^}]*min-inline-size: 0;[^}]*white-space: normal;/);
  });
  it('tightens the edge cells too, so the table fits a 320px screen in Arabic', () => {
    expect(containerRules('48rem')).toMatch(/\.fit :is\(th, td\):is\(:first-child, :last-child\) \{\s*padding-inline: var\(--space-1\);/);
  });
  it('keeps the stage total under the stage name', () => {
    expect(css()).toMatch(/^\.columnHead \{[^}]*justify-items: start;/m);
    expect(css()).toMatch(/^\.tiles \{[^}]*minmax\(min\(100%, calc\(var\(--space-8\) \* 4\)\), 1fr\)/m); // room for a six-figure amount beside the tablet menu
  });
});

describe.each(['en', 'ar'] as const)('crm screens (%s)', (locale) => {
  const t = (locale === 'ar' ? ar : en).crm;
  const { leads, opportunities } = sampleFor(locale);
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
    const out = render(locale, <LeadRecord allowed hidden={asOwner} id={lead.id} />);
    expect(out).toContain(`<bdi>${lead.name}</bdi>`);
    expect(out).toContain(`<bdi dir="ltr">${lead.mobile}</bdi>`);
    expect(out).toContain(t.activities.title);
  });
  it('shows record state apart from the stage, and the lost reason on a lost opportunity', () => {
    const quoted = render(locale, <OpportunityRecord allowed hidden={oppAsOwner} id={open.id} />);
    expect(quoted).toContain(t.state.quotation);
    expect(quoted).toContain(crm.stages.find((s) => s.id === open.stageId)!.labels[locale]);
    expect(quoted).not.toContain(t.fields.lostReason);
    expect(render(locale, <OpportunityRecord allowed hidden={oppAsOwner} id={lost.id} />)).toContain(t.fields.lostReason);
  });
  it('offers no write control on any screen', () => {
    for (const el of [<Pipeline allowed rows={opportunities} />, <LeadList allowed rows={leads} />, <LeadRecord allowed hidden={asOwner} id={lead.id} />, <OpportunityRecord allowed hidden={oppAsOwner} id={open.id} />]) {
      expect(render(locale, el)).not.toMatch(/<(button|input|select|textarea|form)\b|draggable="true"/);
    }
  });
  it('shows the denied message and no data when not allowed', () => {
    for (const el of [<Pipeline allowed={false} rows={opportunities} />, <LeadList allowed={false} rows={leads} />, <LeadRecord allowed={false} hidden={asOwner} id={lead.id} />, <OpportunityRecord allowed={false} hidden={oppAsOwner} id={open.id} />]) {
      const out = render(locale, el);
      expect(out).toContain(t.denied);
      expect(out).not.toContain(lead.name);
      expect(out).not.toContain(open.title);
      expect(out).toMatch(/<h1[ >]/);
    }
  });
  it('keeps a heading when the record is not found', () => {
    for (const el of [<LeadRecord allowed hidden={asOwner} id="nope" />, <OpportunityRecord allowed hidden={oppAsOwner} id="nope" />]) {
      const out = render(locale, el);
      expect(out).toContain(t.notFound);
      expect(out).toMatch(/<h1[ >]/);
    }
  });
  it('leaves a hidden field out of the record, label and value', () => {
    const rep = render(locale, <LeadRecord allowed hidden={hiddenFor('lead', ['sales_rep'])} id={lead.id} />);
    const opp = render(locale, <OpportunityRecord allowed hidden={hiddenFor('opportunity', ['sales_rep'])} id={open.id} />);
    for (const out of [rep, opp]) {
      expect(out).not.toContain(t.fields.mobile);
      expect(out).not.toContain('+966');
    }
  });
  it('totals the rows passed in, not the whole pipeline', () => {
    const out = render(locale, <Pipeline allowed rows={opportunities.filter((o) => o.id === 'opp-2')} />);
    expect(out).toContain('12,500.00');
    expect(out).toContain('1,250.00');
    expect(out).not.toContain('176,500.00');
  });
  it('keeps outcome and value on a phone: only customer and reason drop out, both on the record', () => {
    const out = render(locale, <Pipeline allowed rows={opportunities} />);
    const hidden = [...out.matchAll(/<th scope="col" class="[^"]*secondary[^"]*">([^<]*)</g)].map((m) => m[1]);
    expect(hidden).toEqual([t.fields.customer, t.fields.lostReason]);
    expect(containerRules('36rem')).toMatch(/\.secondary \{\s*display: none;/);
    const record = render(locale, <OpportunityRecord allowed hidden={oppAsOwner} id={lost.id} />);
    expect(record).toContain(t.fields.customer);
    expect(record).toContain(`<bdi>${lost.customer}</bdi>`);
    expect(record).toContain(t.fields.lostReason);
    expect(record).toContain(crm.lostReasons.find((r) => r.id === lost.lostReasonId)!.labels[locale]);
  });
  it('keeps the customer in view under the title on a phone', () => {
    const out = render(locale, <Pipeline allowed rows={opportunities} />);
    const rows = [...out.matchAll(/<th scope="row"[^>]*>([\s\S]*?)<\/th>/g)].map((m) => m[1]);
    const closed = opportunities.filter((o) => !openStages.some((s) => s.id === o.stageId));
    expect(rows).toHaveLength(closed.length);
    closed.forEach((o, i) => expect(rows[i]).toMatch(new RegExp(`<span class="[^"]*phoneOnly[^"]*"><bdi>${literal(o.customer)}</bdi></span>`)));
    // Shown only where the customer column is gone, so it is never there twice.
    expect(css()).toMatch(/^\.phoneOnly \{\s*display: none;/m);
    expect(containerRules('36rem')).toMatch(/\.phoneOnly \{\s*display: block;/);
  });
  it('wraps the leads table on a phone and hides none of its columns', () => {
    const out = render(locale, <LeadList allowed rows={leads} />);
    expect(out).toMatch(/<div class="[^"]*_fit_[^"]*"[^>]*><div class="[^"]*_wrap_[^"]*"[^>]*><table/);
    expect(out.match(/<th scope="col"/g)).toHaveLength(3);
    expect(out).not.toMatch(/class="[^"]*secondary/);
  });
  it('shows empty states', () => {
    expect(render(locale, <Pipeline allowed rows={[]} />)).toContain(t.pipeline.empty);
    expect(render(locale, <LeadList allowed rows={[]} />)).toContain(t.leads.empty);
  });
});

describe.each(['en', 'ar'] as const)('crm sidebar link and title (%s)', (locale) => {
  const all = locale === 'ar' ? ar : en;
  const nav = (roles: string[]) => {
    if (fixtureSession.status !== 'ready') throw new Error('fixture session');
    return renderToStaticMarkup(
      <NextIntlClientProvider locale={locale} messages={{ shell: all.shell, marks: all.marks }} timeZone="UTC">
        <SideNav access={{ status: 'ready', plan: readPlan(samplePlan)! }} claims={{ ...fixtureSession.claims, roles }} onNavigate={() => {}} />
      </NextIntlClientProvider>,
    );
  };
  it('links to CRM only for the module roles', () => {
    for (const r of ['owner', 'sales_rep']) {
      expect(nav([r])).toMatch(/href="\/crm\/?"/);
      expect(nav([r])).toContain(all.shell.nav.crm);
    }
    expect(nav(['accountant'])).not.toMatch(/href="\/crm/);
  });
  it('has a page title', () => {
    expect(all.pwa.pageTitle.crm).toBeTruthy();
    expect(readFileSync(join(__dirname, '../RouteTitle.tsx'), 'utf8')).toMatch(/ROUTES = \[[^\]]*'crm'/);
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

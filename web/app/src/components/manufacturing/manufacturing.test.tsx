// @vitest-environment jsdom
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import type { ReactElement } from 'react';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { renderToStaticMarkup } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import { describe, expect, it, vi } from 'vitest';
import ar from '../../../messages/ar.json';
import en from '../../../messages/en.json';
import contract from '../../../../../contracts/examples/blueprint-modules-minimal.json';
import { boms, items, manufacturing, maySee, operations, workOrders, workOrderStatuses, workstations } from './fixture';
import { BomList, BomRecord, WorkOrderList, WorkOrderRecord } from './ManufacturingViews';
import { ManufacturingScreen } from './ManufacturingScreens';
import { SessionProvider } from '../shell/SessionProvider';
import { readPlan } from '../../access/plan';
import { samplePlan } from '../../access/sample';
import { SideNav } from '../shell/SideNav';
import { fixtureSession } from '../../lib/session';

const running = workOrders.find((o) => o.status === 'in_progress')!;
const table = boms.find((b) => b.lines.some((l) => l.bomId))!;
const render = (locale: 'ar' | 'en', el: ReactElement) =>
  renderToStaticMarkup(
    <NextIntlClientProvider locale={locale} messages={{ manufacturing: locale === 'ar' ? ar.manufacturing : en.manufacturing }} timeZone="UTC" onError={(e) => { throw e; }}>
      {el}
    </NextIntlClientProvider>,
  );
const entries = (o: unknown, p = ''): Array<[string, string]> =>
  Object.entries(o as Record<string, unknown>).flatMap(([k, v]) =>
    typeof v === 'object' && v !== null ? entries(v, `${p}${k}.`) : [[`${p}${k}`, String(v)] as [string, string]],
  );
const ids = (list: ReadonlyArray<{ id: string }>) => list.map((x) => x.id);

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

/** React reports a repeated key only on a client render. */
function mountedErrors(el: ReactElement) {
  const spy = vi.spyOn(console, 'error').mockImplementation(() => {});
  const root = createRoot(document.createElement('div'));
  act(() => root.render(
    <NextIntlClientProvider locale="en" messages={{ manufacturing: en.manufacturing }} timeZone="UTC">
      {el}
    </NextIntlClientProvider>,
  ));
  const calls = [...spy.mock.calls];
  act(() => root.unmount());
  spy.mockRestore();
  return calls;
}

describe('manufacturing fixture follows the BPL-054 contract', () => {
  const m = contract.modules.manufacturing;
  it('mirrors the example roles, BOM and operations settings', () => {
    expect(manufacturing.roles).toEqual(m.roles);
    expect(manufacturing.bom).toEqual(m.bom);
    expect(manufacturing.operations).toEqual(m.operations);
  });
  it('references only declared items, BOMs, operations and workstations', () => {
    const lineItems = [...boms.flatMap((b) => [b.itemId, ...b.lines.map((l) => l.itemId)]), ...workOrders.flatMap((o) => o.materials.map((x) => x.itemId))];
    for (const id of lineItems) expect(ids(items)).toContain(id);
    for (const b of boms) for (const l of b.lines) if (l.bomId) expect(boms.find((x) => x.id === l.bomId)?.itemId).toBe(l.itemId);
    for (const x of [...boms.flatMap((b) => b.operations), ...workOrders.flatMap((o) => o.jobCards)]) {
      expect(ids(operations)).toContain(x.operationId);
      expect(ids(workstations)).toContain(x.workstationId);
    }
    for (const o of workOrders) {
      expect(ids(boms)).toContain(o.bomId);
      expect(workOrderStatuses).toContain(o.status);
    }
  });
  it('holds no cost, rate or valuation field (rigid zone)', () => {
    const keys = new Set<string>();
    JSON.stringify({ items, boms, workOrders }, (k, v) => (keys.add(k), v));
    for (const k of keys) expect(k).not.toMatch(/cost|rate|amount|price|valuation|account|tax/i);
  });
  it('lets only the module roles in', () => {
    expect(maySee(['owner'])).toBe(true);
    expect(maySee(['sales_rep'])).toBe(false);
    expect(maySee([])).toBe(false);
  });
});

describe.each(['en', 'ar'] as const)('manufacturing screens (%s)', (locale) => {
  const t = (locale === 'ar' ? ar : en).manufacturing;
  const name = (id: string) => items.find((i) => i.id === id)!.name[locale];
  const screens = (allowed: boolean) => [
    <WorkOrderList key="1" allowed={allowed} rows={workOrders} />,
    <WorkOrderRecord key="2" allowed={allowed} id={running.id} />,
    <BomList key="3" allowed={allowed} rows={boms} />,
    <BomRecord key="4" allowed={allowed} id={table.id} />,
  ];

  it('lists work orders with status and a link to each record', () => {
    const out = render(locale, <WorkOrderList allowed rows={workOrders} />);
    for (const o of workOrders) {
      expect(out).toMatch(new RegExp(`href="/manufacturing/work-orders/${o.id}/?"`));
      expect(out).toContain(t.status[o.status]);
    }
  });
  it('shows a work order with its BOM, materials and job cards', () => {
    const out = render(locale, <WorkOrderRecord allowed id={running.id} />);
    expect(out).toMatch(new RegExp(`href="/manufacturing/boms/${running.bomId}/?"`));
    for (const m of running.materials) expect(out).toContain(name(m.itemId));
    for (const c of running.jobCards) expect(out).toContain(c.code);
    expect(out).toContain('3.2');
  });
  it('lists BOMs with a link to each record', () => {
    const out = render(locale, <BomList allowed rows={boms} />);
    for (const b of boms) expect(out).toMatch(new RegExp(`href="/manufacturing/boms/${b.id}/?"`));
  });
  it('shows BOM components, the sub-assembly link and operations', () => {
    const out = render(locale, <BomRecord allowed id={table.id} />);
    for (const l of table.lines) expect(out).toContain(name(l.itemId));
    expect(out).toMatch(/href="\/manufacturing\/boms\/bom-frame\/?"/);
    expect(out).toContain(operations.find((o) => o.id === 'assemble')!.labels[locale]);
  });
  it('offers no write control on any screen', () => {
    for (const el of screens(true)) expect(render(locale, el)).not.toMatch(/<(button|input|select|textarea|form)\b/);
  });
  it('shows the denied message and no data when not allowed', () => {
    for (const el of screens(false)) {
      const out = render(locale, el);
      expect(out).toContain(t.denied);
      expect(out).not.toContain(running.code);
      expect(out).not.toContain(table.code);
      expect(out).toMatch(/<h1[ >]/);
    }
  });
  it('keeps a heading when the record is not found', () => {
    for (const el of [<WorkOrderRecord key="w" allowed id="nope" />, <BomRecord key="b" allowed id="nope" />]) {
      const out = render(locale, el);
      expect(out).toContain(t.notFound);
      expect(out).toMatch(/<h1[ >]/);
    }
  });
  it('shows empty states', () => {
    expect(render(locale, <WorkOrderList allowed rows={[]} />)).toContain(t.workOrders.empty);
    expect(render(locale, <BomList allowed rows={[]} />)).toContain(t.boms.empty);
    expect(render(locale, <WorkOrderRecord allowed id="wo-4" />)).toContain(t.materials.empty);
  });
});

describe.each(['en', 'ar'] as const)('manufacturing review findings (%s)', (locale) => {
  const t = (locale === 'ar' ? ar : en).manufacturing;
  const off = (over: { multiLevel?: boolean; withOperations?: boolean; jobCards?: boolean }) => ({
    ...manufacturing,
    bom: { multiLevel: over.multiLevel ?? true, withOperations: over.withOperations ?? true },
    operations: { enabled: true, jobCards: over.jobCards ?? true },
  });
  it('leaves out what the module settings turn off', () => {
    const flat = render(locale, <BomRecord allowed id={table.id} settings={off({ multiLevel: false })} />);
    expect(flat).not.toContain(t.fields.subAssembly);
    expect(flat).not.toMatch(/href="\/manufacturing\/boms\/bom-frame/);
    expect(render(locale, <BomRecord allowed id={table.id} settings={off({ withOperations: false })} />)).not.toContain(t.operations.title);
    expect(render(locale, <WorkOrderRecord allowed id={running.id} settings={off({ jobCards: false })} />)).not.toContain(t.jobCards.title);
  });
  it('marks the section, not the page, as current on a record', () => {
    expect(render(locale, <BomRecord allowed id={table.id} />)).toContain('aria-current="true"');
    expect(render(locale, <BomList allowed rows={boms} />)).toContain('aria-current="page"');
  });
  it('names the fields card and gives each status an icon beside its word', () => {
    const out = render(locale, <WorkOrderRecord allowed id={running.id} />);
    expect(out).toContain(`aria-label="${t.workOrders.record}"`);
    expect(out).toMatch(/data-tone="warning"[^>]*><span aria-hidden="true"[^>]*><svg/);
  });
});

describe.each(['en', 'ar'] as const)('manufacturing design pass (%s)', (locale) => {
  const t = (locale === 'ar' ? ar : en).manufacturing;
  const name = (id: string) => items.find((i) => i.id === id)!.name[locale];
  const dom = (el: ReactElement) => new DOMParser().parseFromString(render(locale, el), 'text/html');
  const made = (bomId: string) => name(boms.find((b) => b.id === bomId)!.itemId);
  const records = [...workOrders.map((o) => <WorkOrderRecord key={o.id} allowed id={o.id} />), ...boms.map((b) => <BomRecord key={b.id} allowed id={b.id} />)];

  it('says on every record that the data is made up', () => {
    for (const el of records) expect(render(locale, el)).toContain(t.sampleNotice);
  });
  it('heads a record with its number, what it makes and, for a work order, its status', () => {
    for (const o of workOrders) {
      const head = dom(<WorkOrderRecord allowed id={o.id} />).querySelector('header')!;
      expect(head.querySelector('h1')!.textContent).toBe(o.code);
      expect(head.textContent).toContain(made(o.bomId));
      expect(head.textContent).toContain(t.status[o.status]);
    }
    for (const b of boms) {
      const head = dom(<BomRecord allowed id={b.id} />).querySelector('header')!;
      expect(head.querySelector('h1')!.textContent).toBe(b.code);
      expect(head.textContent).toContain(name(b.itemId));
    }
  });
  it('gives every work order the same figures, date and status in the list and on its record', () => {
    const rows = [...dom(<WorkOrderList allowed rows={workOrders} />).querySelectorAll('tbody tr')];
    workOrders.forEach((o, i) => {
      const record = dom(<WorkOrderRecord allowed id={o.id} />);
      const field = (label: string) => [...record.querySelectorAll('dt')].find((d) => d.textContent === label)!.nextElementSibling!.textContent;
      const cells = [...rows[i]!.children].map((c) => c.textContent);
      expect([cells[3], cells[4], cells[5]]).toEqual([field(t.fields.planned), field(t.fields.produced), field(t.fields.start)]);
      expect(record.querySelector('header')!.textContent).toContain(cells[2]!);
    });
  });
  it('puts the item under the number where a phone hides its column', () => {
    const rows = [...dom(<WorkOrderList allowed rows={workOrders} />).querySelectorAll('tbody tr')];
    workOrders.forEach((o, i) => expect(rows[i]!.querySelector('th [class*="phoneOnly"]')!.textContent).toBe(made(o.bomId)));
    const sheet = readFileSync(join(__dirname, 'Manufacturing.module.css'), 'utf8');
    expect(sheet).toMatch(/\n\.phoneOnly \{\s*display: none;/);
    expect(sheet).toMatch(/@container \(width < 36rem\) \{\s*\.wide \{\s*display: none;\s*\}\s*\.phoneOnly \{\s*display: block;/);
  });
  it('breaks a long name without spaces inside its place, under the number and in the page header', () => {
    const sheet = readFileSync(join(__dirname, 'Manufacturing.module.css'), 'utf8');
    expect(sheet.match(/\n\.muted \{[^}]*\}/)![0]).toContain('overflow-wrap: anywhere;');
    // Under the number `anywhere` narrows the column to the number's width and splits a size such as 1200x600x900.
    expect(sheet.match(/\n {2}\.phoneOnly \{[^}]*\}/)![0]).toContain('overflow-wrap: break-word;');
  });
  it('pads each empty sentence inside its table', () => {
    for (const [el, sentence] of [
      [<WorkOrderList key="w" allowed rows={[]} />, t.workOrders.empty],
      [<BomList key="b" allowed rows={[]} />, t.boms.empty],
      [<WorkOrderRecord key="r" allowed id="wo-4" />, t.materials.empty],
    ] as const) {
      expect(dom(el).querySelector('td [class*="emptyLine"]')!.textContent).toBe(sentence);
    }
  });
  it('starts an empty sentence in line with its table, and keeps a record date on one line', () => {
    const sheet = readFileSync(join(__dirname, 'Manufacturing.module.css'), 'utf8');
    const empty = sheet.match(/\.emptyLine \{[^}]*\}/)![0];
    expect(empty).toContain('padding-block: var(--space-2);');
    expect(empty).not.toMatch(/padding(-inline)?:/); // the cell already gives the sides
    for (const o of workOrders) expect(dom(<WorkOrderRecord allowed id={o.id} />).querySelector('dd time')!.className).toMatch(/number/);
  });

  // Each cell against the stored value and its unit, under its own header.
  const amount = (value: string, itemId: string) => `${value} ${t.unit[items.find((i) => i.id === itemId)!.unit]}`;
  const tables = (el: ReactElement) =>
    [...dom(el).querySelectorAll('table')].map((table) => {
      const heads = [...table.querySelectorAll('thead th')].map((h) => h.textContent!);
      return [...table.querySelectorAll('tbody tr')].map((row) => Object.fromEntries([...row.children].map((c, i) => [heads[i]!, c.textContent!])));
    });
  const fields = (el: ReactElement) => Object.fromEntries([...dom(el).querySelectorAll('dt')].map((d) => [d.textContent!, d.nextElementSibling!.textContent!]));
  const columns = (rows: Array<Record<string, string>>, keys: string[]) => rows.map((row) => keys.map((k) => row[k]));
  const made_ = (o: (typeof workOrders)[number]) => boms.find((b) => b.id === o.bomId)!.itemId;

  it('shows the stored planned and produced quantities, with units, in the work order list and on each record', () => {
    const [list] = tables(<WorkOrderList allowed rows={workOrders} />);
    expect(columns(list!, [t.fields.planned, t.fields.produced])).toEqual(workOrders.map((o) => [amount(o.quantity, made_(o)), amount(o.produced, made_(o))]));
    for (const o of workOrders) {
      const card = fields(<WorkOrderRecord allowed id={o.id} />);
      expect([card[t.fields.planned], card[t.fields.produced]]).toEqual([amount(o.quantity, made_(o)), amount(o.produced, made_(o))]);
    }
  });
  it('shows the stored required, transferred, planned and completed quantities on a work order', () => {
    for (const o of workOrders.filter((x) => x.materials.length && x.jobCards.length)) {
      const [materials, cards] = tables(<WorkOrderRecord allowed id={o.id} />);
      expect(columns(materials!, [t.fields.required, t.fields.transferred])).toEqual(o.materials.map((m) => [amount(m.required, m.itemId), amount(m.transferred, m.itemId)]));
      expect(columns(cards!, [t.fields.planned, t.fields.completed])).toEqual(o.jobCards.map((c) => [amount(c.quantity, made_(o)), amount(c.completed, made_(o))]));
    }
  });
  it('shows the stored quantities of each bill of materials in the list and on its record', () => {
    const [list] = tables(<BomList allowed rows={boms} />);
    expect(columns(list!, [t.fields.makes])).toEqual(boms.map((b) => [amount(b.quantity, b.itemId)]));
    for (const b of boms) {
      expect(fields(<BomRecord allowed id={b.id} />)[t.fields.makes]).toBe(amount(b.quantity, b.itemId));
      const [components] = tables(<BomRecord allowed id={b.id} />);
      expect(columns(components!, [t.fields.quantity])).toEqual(b.lines.map((l) => [amount(l.quantity, l.itemId)]));
    }
  });
  it('hides the item column where the item already stands under the number', () => {
    const table = dom(<WorkOrderList allowed rows={workOrders} />).querySelector('table')!;
    const item = [...table.querySelectorAll('thead th')].findIndex((h) => h.textContent === t.fields.item);
    for (const row of table.querySelectorAll('tr')) expect(row.children[item]!.className).toMatch(/wide/);
  });
});

describe('manufacturing repeated rows', () => {
  it('renders a repeated material, component or operation without a key clash', () => {
    for (const [list, el] of [
      [running.materials, <WorkOrderRecord key="w" allowed id={running.id} />],
      [table.lines, <BomRecord key="l" allowed id={table.id} />],
      [table.operations, <BomRecord key="o" allowed id={table.id} />],
    ] as const) {
      const rows = list as unknown[];
      expect(rows.length).toBeGreaterThan(0);
      rows.push(rows[0]);
      try {
        expect(mountedErrors(el)).toEqual([]);
      } finally {
        rows.pop();
      }
    }
  });
});

describe('manufacturing host screen', () => {
  const host = (roles: string[]) => {
    if (fixtureSession.status !== 'ready') throw new Error('fixture session');
    return renderToStaticMarkup(
      <NextIntlClientProvider locale="en" messages={{ manufacturing: en.manufacturing }} timeZone="UTC">
        <SessionProvider initial={{ ...fixtureSession, claims: { ...fixtureSession.claims, roles } }}>
          <ManufacturingScreen view="workOrder" id={running.id} />
        </SessionProvider>
      </NextIntlClientProvider>,
    );
  };
  it('takes the caller roles from the session', () => {
    expect(host(['owner'])).toContain(running.code);
    expect(host(['accountant'])).toContain(en.manufacturing.denied);
    expect(host(['accountant'])).not.toContain(running.code);
  });
});

describe.each(['en', 'ar'] as const)('manufacturing sidebar link and title (%s)', (locale) => {
  const all = locale === 'ar' ? ar : en;
  const nav = (roles: string[]) => {
    if (fixtureSession.status !== 'ready') throw new Error('fixture session');
    return renderToStaticMarkup(
      <NextIntlClientProvider locale={locale} messages={{ shell: all.shell, marks: all.marks }} timeZone="UTC">
        <SideNav access={{ status: 'ready', plan: readPlan(samplePlan)! }} claims={{ ...fixtureSession.claims, roles }} onNavigate={() => {}} />
      </NextIntlClientProvider>,
    );
  };
  it('links to manufacturing only for the module roles', () => {
    expect(nav(['owner'])).toMatch(/href="\/manufacturing\/?"/);
    expect(nav(['owner'])).toContain(all.shell.nav.manufacturing);
    expect(nav(['accountant'])).not.toMatch(/href="\/manufacturing/);
  });
  it('has a page title', () => {
    expect(all.pwa.pageTitle.manufacturing).toBeTruthy();
    expect(readFileSync(join(__dirname, '../RouteTitle.tsx'), 'utf8')).toMatch(/ROUTES = \[[^\]]*'manufacturing'/);
  });
});

describe('manufacturing i18n, tokens and names', () => {
  const files = readdirSync(__dirname).filter((f) => !f.includes('.test.'));
  const source = files.map((f) => readFileSync(join(__dirname, f), 'utf8')).join('\n');
  it('has matching keys, and Arabic text in Arabic', () => {
    const e = new Map(entries(en.manufacturing));
    const a = new Map(entries(ar.manufacturing));
    expect([...a.keys()].sort()).toEqual([...e.keys()].sort());
    for (const [, v] of a) expect(v).toMatch(/[؀-ۿ]/);
  });
  it('highlights the section tab for any aria-current value', () => {
    const css = readFileSync(join(__dirname, 'Manufacturing.module.css'), 'utf8');
    expect(css).toContain('.tab[aria-current] {');
    expect(css).not.toContain('.tab[aria-current=');
  });
  it('uses tokens only', () => {
    for (const f of files.filter((x) => x.endsWith('.css'))) {
      expect(readFileSync(join(__dirname, f), 'utf8')).not.toMatch(/#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(/);
    }
  });
  it('shows no engine name', () => {
    for (const n of ['fra' + 'ppe', 'erp' + 'next']) expect((source + JSON.stringify([en.manufacturing, ar.manufacturing])).toLowerCase()).not.toContain(n);
  });
});

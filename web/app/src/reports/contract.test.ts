// WEB-006: the contract's own examples (contracts/examples/report-routes-*.json), the web's sample homes and the schema's
// error codes through the two real HTTP adapters. Checks key names (against the schema), values passing through unchanged,
// required and optional fields, and each code. A new example file is picked up by its shape. Schema types are not read
// here, so a type change made only in the schema on the list rows or the month basis still passes.
import { readdirSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { CODES as DEPARTMENT_CODES, createHttpDepartmentsPort, DEPARTMENTS_PATH } from '../departments/httpPort';
import { fixtureHomes } from '../departments/fixture';
import type { DepartmentId } from '../departments/types';
import { CODES as REPORT_CODES, createHttpReportsPort, REPORTS_PATH, RUN_PATH } from './httpPort';

type Json = Record<string, unknown>;
type Schema = {
  $ref?: string;
  properties?: Record<string, Schema>;
  required?: string[];
  additionalProperties?: boolean;
  items?: Schema;
  oneOf?: Schema[];
  enum?: string[];
};
type Kind = 'reportsList' | 'runRequest' | 'runResult' | 'departmentsList' | 'departmentHome' | 'error';

const CONTRACTS = join(dirname(fileURLToPath(import.meta.url)), '../../../../contracts');
const read = (path: string) => JSON.parse(readFileSync(join(CONTRACTS, path), 'utf-8')) as Json;
const DEFS = (read('report-routes.schema.json') as { $defs: Record<string, Schema> }).$defs;
const FILES = readdirSync(join(CONTRACTS, 'examples')).filter((f) => /^report-routes-.*\.json$/.test(f)).sort();

// Told apart by the key only that body has, so a variant under any file name is routed without editing this file.
const MARKS: ReadonlyArray<[string, Kind]> = [
  ['reports', 'reportsList'],
  ['rows', 'runResult'],
  ['as_of', 'runRequest'],
  ['departments', 'departmentsList'],
  ['figures', 'departmentHome'],
  ['code', 'error'],
];
const kindOf = (file: string, body: Json) => {
  const kind = MARKS.find(([key]) => key in body)?.[1];
  if (!kind) throw new Error(`${file} matches no route body: the contract or this test has drifted`);
  return kind;
};
const EXAMPLES = FILES.map((file) => {
  const body = read(`examples/${file}`);
  return { file, body, kind: kindOf(file, body) };
});
// The home example has empty lists and no month figure, and there is one error example. The web's own sample homes fill
// the lists, and the schema names every code. Neither is a contract example, so neither counts as one below.
const HOMES = fixtureHomes.map((h) => ({ file: `sample home ${h.id}`, body: h as unknown as Json, kind: 'departmentHome' as const }));
const CODES = DEFS.error.properties!.code.enum!.map((code) => ({ file: `code ${code}`, body: { code } as Json, kind: 'error' as const }));

type Path = Array<string | number>;
/** Walks a body beside its schema: every key the schema does not name, lacks, requires or leaves optional. */
function walk(value: unknown, schema: Schema, at: Path = [], out = { unknown: [] as string[], missing: [] as string[], required: [] as Path[], optional: [] as Path[] }) {
  const s = schema.$ref ? DEFS[schema.$ref.split('/').pop()!] : schema;
  if (Array.isArray(value)) {
    value.forEach((v, i) => walk(v, s.items!, [...at, i], out));
  } else if (typeof value === 'object' && value !== null) {
    const keys = Object.keys(value);
    // A figure's basis is one of two closed shapes.
    const shape = s.properties ? s : (s.oneOf!.find((o) => keys.every((k) => k in o.properties!)) ?? s.oneOf![0]);
    for (const k of keys) {
      if (!Object.hasOwn(shape.properties!, k)) out.unknown.push([...at, k].join('.'));
      else {
        if (!shape.required?.includes(k)) out.optional.push([...at, k]);
        walk((value as Json)[k], shape.properties![k], [...at, k], out);
      }
    }
    for (const k of shape.required ?? []) {
      if (!keys.includes(k)) out.missing.push([...at, k].join('.'));
      else out.required.push([...at, k]);
    }
  }
  return out;
}

const without = (body: Json, path: Path) => {
  const copy = structuredClone(body);
  const parent = path.slice(0, -1).reduce<unknown>((o, k) => (o as Json)[k], copy) as Json;
  delete parent[path[path.length - 1]];
  return copy;
};

const sent: Array<{ path: string; method?: string; body?: unknown }> = [];
const answering = (body: unknown, status = 200) => ({
  fetch: (async (path: string, init?: RequestInit) => {
    sent.push({ path, method: init?.method, body: init?.body ? JSON.parse(init.body as string) : undefined });
    return new Response(JSON.stringify(body), { status });
  }) as typeof fetch,
});

/** Feeds a success body to the adapter for its route; `asked` is the untouched example, which fixes what was asked. */
async function receive(kind: Kind, body: Json, asked: Json): Promise<unknown> {
  if (kind === 'reportsList') return { reports: await createHttpReportsPort(answering(body)).list() };
  if (kind === 'departmentsList') return { departments: await createHttpDepartmentsPort(answering(body)).list() };
  if (kind === 'departmentHome') {
    const a = await createHttpDepartmentsPort(answering(body)).home(asked.id as DepartmentId);
    if (!a.ok) throw new Error(a.code);
    return a.home;
  }
  if (kind === 'runResult') {
    const rows = asked.rows as Array<{ params: Record<string, string> }>;
    const param = (name: string) => rows.map((r) => r.params[name]).find(Boolean);
    const a = await createHttpReportsPort(answering(body)).run(asked.report_id as string, {
      period: param('period') ?? '2026-11',
      as_of: param('as_of') ?? '2026-11-30',
      currency: 'SAR',
    });
    if (!a.ok) throw new Error(a.code);
    return a.result;
  }
  throw new Error(`no success answer for ${kind}`);
}

// The status of each error code, from the table in contracts/report-routes.md section 1.
const STATUS: Record<string, number> = {
  bad_request: 400, denied: 403, rate_limited: 429, other: 500,
  'RPT-001': 422, 'RPT-004': 403, 'RPT-005': 403, 'RPT-007': 503,
  'DEP-001': 403, 'DEP-002': 422, 'DEP-003': 503,
};

describe('report-routes contract examples', () => {
  it('has an example of every route body', () => {
    expect(new Set(EXAMPLES.map((e) => e.kind))).toEqual(new Set(MARKS.map(([, kind]) => kind)));
  });

  it('knows no error code the schema lacks', () => {
    // Never sent under their own code (contracts/report-routes.md section 1 answers them as `other`).
    const notSent = ['RPT-002', 'RPT-003'];
    const schema = DEFS.error.properties!.code.enum!;
    expect([...REPORT_CODES, ...DEPARTMENT_CODES].filter((c) => !schema.includes(c) && !notSent.includes(c))).toEqual([]);
  });

  it('has sample homes that fill every list and a month figure', () => {
    for (const list of ['attention', 'quick', 'recent'] as const) expect(fixtureHomes.some((h) => h[list].length), list).toBe(true);
    expect(fixtureHomes.some((h) => h.figures.some((f) => 'period' in f.basis))).toBe(true);
  });

  describe.each([...EXAMPLES, ...HOMES, ...CODES])('$file', ({ body, kind }) => {
    it('has the schema keys, no more and none missing', () => {
      const { unknown, missing } = walk(body, DEFS[kind]);
      expect({ unknown, missing }).toEqual({ unknown: [], missing: [] });
    });

    if (kind === 'error') {
      const code = body.code as string;
      const status = STATUS[code];
      const reports = createHttpReportsPort(answering(body, status));
      const departments = createHttpDepartmentsPort(answering(body, status));
      const params = { period: '2026-11', as_of: '2026-11-30', currency: 'SAR' };

      it('is refused with its own code by the routes that can send it', async () => {
        expect(status, `no status known for ${code}`).toBeDefined();
        if (!code.startsWith('DEP-')) {
          await expect(reports.list()).rejects.toMatchObject({ code });
          expect(await reports.run('monthly_sales', params)).toEqual({ ok: false, code });
        }
        if (!code.startsWith('RPT-')) {
          await expect(departments.list()).rejects.toMatchObject({ code });
          expect(await departments.home('sales')).toEqual({ ok: false, code });
        }
      });
    } else if (kind === 'runRequest') {
      it('is exactly what the adapter sends', async () => {
        sent.length = 0;
        const { report_id, period, as_of } = body as Record<string, string>;
        await createHttpReportsPort(answering({})).run(report_id, { period, as_of, currency: 'SAR' });
        expect(sent).toStrictEqual([{ path: RUN_PATH, method: 'POST', body }]);
      });
    } else {
      it('is accepted with every value unchanged', async () => {
        sent.length = 0;
        expect(await receive(kind, structuredClone(body), body)).toStrictEqual(body);
        const path = { reportsList: REPORTS_PATH, runResult: RUN_PATH, departmentsList: DEPARTMENTS_PATH, departmentHome: `${DEPARTMENTS_PATH}/${body.id}` }[kind];
        expect(sent.map((s) => s.path)).toEqual([path]);
      });

      it('is refused without any one of its required fields', async () => {
        const { required } = walk(body, DEFS[kind]);
        expect(required.length).toBeGreaterThan(0);
        for (const field of required) {
          await expect(receive(kind, without(body, field), body), `accepted without ${field.join('.')}`).rejects.toThrow();
        }
      });

      it('is accepted without any one of its optional fields', async () => {
        for (const field of walk(body, DEFS[kind]).optional) {
          const less = without(body, field);
          await expect(receive(kind, less, body), `refused without ${field.join('.')}`).resolves.toStrictEqual(less);
        }
      });
    }
  });
});

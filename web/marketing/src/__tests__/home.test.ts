import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import ar from '../../content/home/ar.json';
import en from '../../content/home/en.json';
import { DAILY_SCENES, FAQ_IDS, homeCopy, lookup, MODULE_GROUPS, NAV_ORDER, SETUP_SCENES, TRUST_IDS } from '../site/home';

const shape = (o: unknown, p = ''): string[] => {
  if (Array.isArray(o)) return [...new Set(o.flatMap((v) => shape(v, `${p}[]`)))];
  if (o && typeof o === 'object') return Object.entries(o).flatMap(([k, v]) => shape(v, `${p}.${k}`));
  return [`${p}:${typeof o}`];
};
const texts = (o: unknown): string[] =>
  Array.isArray(o) ? o.flatMap(texts) : o && typeof o === 'object' ? Object.values(o).flatMap(texts) : typeof o === 'string' ? [o] : [];
const modules = MODULE_GROUPS.flatMap((g) => g.modules);

describe('home copy (content/home)', () => {
  it('has the same structure in en and ar', () => {
    expect(shape(ar).sort()).toEqual(shape(en).sort());
    // Block kinds and counts line up per module view and per scene, not just the key sets.
    for (const id of modules) expect(ar.visuals[id as keyof typeof ar.visuals].blocks.map((b) => b.k)).toEqual(en.visuals[id as keyof typeof en.visuals].blocks.map((b) => b.k));
  });

  it('has no empty strings', () => {
    // A table's first column header may be blank on purpose (a label column); everything else must be filled.
    const filled = (v: unknown) => JSON.parse(JSON.stringify(v, (k, x) => (k === 'cols' ? (x as string[]).map((c) => c || '-') : x)));
    for (const c of [en, ar]) expect(texts(filled(c)).filter((t) => !t.trim())).toEqual([]);
  });

  it('keeps the partner wording that must not drift', () => {
    expect(en.closing).toEqual({ l1: 'Crafted by us.', l2: 'Commanded by you.' });
    expect(en.hero.line1).toBe('Bring sales, stock and accounts together.');
  });

  it('never names the engine, uses forbidden claims, or writes the brand in Arabic script', () => {
    const banned = new RegExp(['fra' + 'ppe', 'erp' + 'next', 'certified', 'compliant', 'guaranteed', 'coming soon'].join('|'), 'i');
    for (const c of [en, ar]) expect(texts(c).filter((t) => banned.test(t))).toEqual([]);
    expect(texts(ar).join(' ')).not.toMatch(/سيشنا|سشنا/);
  });

  it('has copy and a sample view for every module in every group', () => {
    expect(new Set(modules).size).toBe(modules.length);
    expect(Object.keys(en.visuals).sort()).toEqual([...modules].sort());
    for (const l of ['en', 'ar'] as const) {
      const copy = homeCopy(l);
      for (const id of modules) {
        expect(lookup(copy, `module.${id}.title`)).toBeTruthy();
        expect(lookup(copy, `module.${id}.description`)).toBeTruthy();
        expect(copy.visuals[id].blocks.length).toBeGreaterThan(0);
      }
      for (const g of MODULE_GROUPS) { lookup(copy, `group.${g.id}.title`); lookup(copy, `group.${g.id}.description`); }
      for (const id of FAQ_IDS) { lookup(copy, `faq.${id}.title`); lookup(copy, `faq.${id}.description`); }
      for (const id of TRUST_IDS) { lookup(copy, `trust.${id}.title`); lookup(copy, `trust.${id}.description`); }
    }
  });

  it('has the eight product-screen scenes with a valid highlight and sidebar entry', () => {
    for (const l of ['en', 'ar'] as const) {
      const { screens } = homeCopy(l);
      for (const [kind, ids] of [['setup', SETUP_SCENES], ['daily', DAILY_SCENES]] as const) {
        expect(Object.keys(screens[kind])).toEqual([...ids]);
        for (const id of ids) {
          const s = screens[kind][id];
          expect(s.highlight).toBeLessThan(s.blocks.length);
          expect(NAV_ORDER as readonly string[]).toContain(s.active);
        }
      }
      expect(Object.keys(homeCopy(l).chrome.nav).sort()).toEqual([...NAV_ORDER].sort());
    }
  });

  it('resolves every literal key the home components ask for', () => {
    const dir = join(__dirname, '../components/home');
    const keys = new Set<string>();
    for (const f of readdirSync(dir).filter((n) => n.endsWith('.tsx'))) {
      for (const m of readFileSync(join(dir, f), 'utf8').matchAll(/\bt\(\s*'([a-zA-Z0-9.]+)'\s*\)/g)) keys.add(m[1]);
    }
    expect(keys.size).toBeGreaterThan(30);
    for (const l of ['en', 'ar'] as const) for (const k of keys) expect(() => lookup(homeCopy(l), k), `${l} ${k}`).not.toThrow();
    // Templated keys.
    for (const l of ['en', 'ar'] as const) {
      const c = homeCopy(l);
      for (const n of [1, 2, 3, 4]) for (const k of [`hero.ask.p${n}`, `hero.ask.r${n}`, `visual.tool${n}`, `visual.cost${n}`, `visual.fix${n}`, `pipe.s${n}`, `pipe.s${n}d`]) lookup(c, k);
      for (const n of [1, 2, 3]) for (const k of [`problem.pain${n}.title`, `problem.pain${n}.description`, `hero.benefit${n}`]) lookup(c, k);
      for (const id of ['setup', 'daily', 'trust']) lookup(c, `nav.${id}`);
      for (const id of ['setup', 'daily', 'trust']) lookup(c, `${id}.title`);
    }
  });

  it('has a chapter label for each of the five chapters and a bridge for the first four', () => {
    for (const l of ['en', 'ar'] as const) {
      const c = homeCopy(l);
      for (const id of ['problem', 'setup', 'daily', 'platform', 'trust']) lookup(c, `chapter.${id}.label`);
      for (const id of ['problem', 'setup', 'daily', 'platform']) lookup(c, `chapter.${id}.next`);
      lookup(c, 'chapter.nav'); lookup(c, 'chapter.next');
    }
  });
});

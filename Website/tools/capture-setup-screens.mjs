import { chromium } from '@playwright/test';
// reveal regions from the live DOM, so highlight boxes match each language exactly.
// Usage: node tools/capture-setup-screens.mjs <out-dir>  -> <out-dir>/*.jpg; regions to src/data/setup-regions.json
import { chromium } from '../node_modules/playwright/index.mjs';
import { writeFileSync } from 'node:fs';
const out = process.argv[2];
const W = 1440, H = 900;
const scenes = {
  talk: { path: '/onboarding/', prep: async p => { await p.locator('[class*="_actions__"] button').last().click(); await p.waitForTimeout(700); },
    regions: ['[class*="_band__"]', 'ol[class*="_steps__"]', p => p.locator('#onboarding-title').locator('xpath=ancestor::div[contains(@class,"_root__")][1]')], highlight: 'ul[class*="_points__"]' },
  blueprint: { path: '/blueprint/', prep: async () => {},
    regions: [['[class*="_titleRow__"]', 'p[class*="_intro__"]'], '[class*="_cover__"] [class*="_journey__"]', 'dl[class*="_summary__"]', '#bp-modules', 'nav[class*="_toc__"]'], highlight: '[class*="_cover__"] [class*="_journey__"]' },
  flows: { path: '/blueprint/', prep: async p => scrollTo(p, '#bp-flows'),
    regions: ['#bp-flows [class*="_sectionHead__"]', '#bp-flows [class*="_diagram__"]', '#bp-flows ol[class*="_steps__"]', '#bp-decision'], highlight: '#bp-flows [class*="_diagram__"]' },
  approve: { path: '/blueprint/', prep: async p => scrollTo(p, '#bp-gaps'),
    regions: ['#bp-gaps [class*="_sectionHead__"]', '#bp-gaps ul', '#bp-profile', '#bp-decision'], highlight: '#bp-decision' },
};
async function scrollTo(p, sel) { await p.locator(sel).evaluate(e => window.scrollTo(0, e.getBoundingClientRect().top + scrollY - 110)); await p.waitForTimeout(500); }
async function firstOf(p, sels) { for (const s of sels) { const l = p.locator(s).first(); if (await l.count()) return l; } }
async function rect(p, spec) {
  const specs = Array.isArray(spec) ? spec : [spec];
  const boxes = [];
  for (const s of specs) { const l = typeof s === 'function' ? await s(p) : p.locator(s).first(); const b = l && await l.boundingBox(); if (b) boxes.push(b); }
  if (!boxes.length) throw new Error('no box for ' + spec);
  let x1 = Math.min(...boxes.map(b => b.x)) - 8, y1 = Math.min(...boxes.map(b => b.y)) - 8;
  let x2 = Math.max(...boxes.map(b => b.x + b.width)) + 8, y2 = Math.max(...boxes.map(b => b.y + b.height)) + 8;
  x1 = Math.max(0, x1); y1 = Math.max(60, y1); x2 = Math.min(W, x2); y2 = Math.min(H, y2);
  return { x: +(x1 / W * 100).toFixed(1), y: +(y1 / H * 100).toFixed(1), w: +((x2 - x1) / W * 100).toFixed(1), h: +((y2 - y1) / H * 100).toFixed(1) };
}
const ltr = (r, rtl) => (rtl ? { ...r, x: +(100 - r.x - r.w).toFixed(1) } : r);
const result = {};
const b = await chromium.launch();
for (const combo of ['en-light', 'en-dark', 'ar-light', 'ar-dark']) {
  const [locale, theme] = combo.split('-');
  const ctx = await b.newContext({ viewport: { width: W, height: H }, deviceScaleFactor: 1.5, reducedMotion: 'reduce' });
  await ctx.addInitScript(([l, t]) => { localStorage.setItem('platform.locale.v1', l); localStorage.setItem('platform.theme.v1.tenant-fixture-synthetic.user-fixture-synthetic', t); }, [locale, theme]);
  const page = await ctx.newPage();
  for (const [id, s] of Object.entries(scenes)) {
    await page.goto('http://127.0.0.1:3124' + s.path, { waitUntil: 'networkidle' });
    await page.addStyleTag({ content: 'nextjs-portal{display:none!important}' });
    await page.waitForTimeout(1200);
    await s.prep(page);
    await page.screenshot({ path: `${out}/setup-${id}-${combo}.jpg`, type: 'jpeg', quality: 84 });
    if (theme === 'light') {
      const rtl = locale === 'ar';
      const regions = []; for (const r of s.regions) regions.push(ltr(await rect(page, r), rtl));
      (result[id] ??= {})[locale] = { regions, highlight: ltr(await rect(page, s.highlight), rtl) };
      const txt = await page.evaluate(() => document.body.innerText + document.title);
      if (/frappe|erpnext/i.test(txt)) console.log('ENGINE NAME FOUND', id, combo);
    }
  }
  await ctx.close();
}
await b.close();
for (const l of ['en', 'ar']) result.approve[l].highlight = result.approve[l].regions[1]; // the gaps list, not the price panel
writeFileSync(new URL('../src/data/setup-regions.json', import.meta.url), JSON.stringify(result, null, 1));
console.log('done');

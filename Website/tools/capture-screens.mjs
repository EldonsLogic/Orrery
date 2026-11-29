import { chromium } from '@playwright/test';
const out = process.argv[2];
const combos = ['en-light', 'en-dark', 'ar-light', 'ar-dark'];
const P = {
  approval: { en: 'What is waiting for my approval?', ar: 'ما الذي ينتظر اعتمادي؟' },
  change: { en: 'Move order SO-00006 to March 9 and make it 450.', ar: 'انقل أمر البيع SO-00006 إلى 9 مارس واجعل قيمته 450.' },
  answer: { en: 'How are our open sales orders?', ar: 'كيف حال أوامر البيع المفتوحة؟' },
};
const browser = await chromium.launch();
for (const combo of combos) {
  const [locale, theme] = combo.split('-');
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1.5, reducedMotion: 'reduce' });
  await ctx.addInitScript(([l, t]) => { localStorage.setItem('platform.locale.v1', l); localStorage.setItem('platform.theme.v1.tenant-fixture-synthetic.user-fixture-synthetic', t); }, [locale, theme]);
  const page = await ctx.newPage();
  const open = async path => { await page.goto('http://127.0.0.1:3124' + path, { waitUntil: 'networkidle' }); await page.addStyleTag({ content: 'nextjs-portal{display:none!important}' }); await page.waitForTimeout(1500); };
  const shot = async name => page.screenshot({ path: `${out}/${name}-${combo}.jpg`, type: 'jpeg', quality: 84 });
  await open('/home/'); await shot('home');
  await open('/blueprint/'); await shot('blueprint');
  for (const [name, text] of Object.entries(P)) {
    await open('/chat/');
    if (name === 'change') await page.locator('input[value=act]').check({ force: true });
    await page.locator('textarea').fill(text[locale]);
    await page.locator('button[type=submit]').click();
    await page.waitForTimeout(4000);
    await shot(name);
  }
  // engine-name check on visible text
  for (const path of ['/home/', '/blueprint/', '/chat/']) { await open(path); const txt = await page.evaluate(() => document.body.innerText + document.title); if (/frappe|erpnext/i.test(txt)) console.log('ENGINE NAME FOUND', combo, path); }
  await ctx.close();
}
await browser.close();
console.log('done');

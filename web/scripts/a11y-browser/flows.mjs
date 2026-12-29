// QA-014: the confirm dialogs that a page opens only after something was done on it. Each is driven by keyboard:
// open, Tab stays inside, Escape closes, focus is back where the person was. `whileOpen` is what else is checked on the open
// dialog (axe): its findings count too.
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
// The import is the one screen of the fixture whose action asks before it writes; the other confirm steps (component
// requests, pack publishing, payroll approval) have their focus tests in jsdom.
export const FLOWS = [
  {
    name: 'importing records',
    path: '/records/customer/import/',
    ready: [
      `const input = document.querySelector('input[type="file"]'); const files = new DataTransfer();
       const head = document.documentElement.lang === 'ar' ? 'اسم العميل' : 'Customer name';
       files.items.add(new File([head + '\\nExample Trading\\n'], 'customers.csv', { type: 'text/csv' }));
       input.files = files.files; input.dispatchEvent(new Event('change', { bubbles: true }))`,
      `[...document.querySelectorAll('main button')].at(-1).click()`,
    ],
    opener: `[...document.querySelectorAll('main button')].at(-1)`,
  },
];

export async function dialog(page, flow, whileOpen = async () => []) {
  const where = `dialog: ${flow.name}:`;
  for (const step of flow.ready) {
    await page.evaluate(`(() => { ${step}; })()`);
    await sleep(150);
  }
  const label = await page.evaluate(`(() => { const b = ${flow.opener}; if (!b || b.disabled) return null; b.focus(); return b.innerText.trim(); })()`);
  if (label === null) {
    return [`${where} the button that opens it was not found or is off`];
  }
  await page.press('Enter');
  await sleep(150);
  const inside = `Boolean(document.querySelector('[role="dialog"]')?.parentElement.contains(document.activeElement))`;
  if (!(await page.evaluate(inside))) return [`${where} it does not open with the focus inside`];
  const found = (await whileOpen(page)).map((f) => `${where} ${f}`);
  for (let i = 0; i < 4; i += 1) {
    await page.press('Tab');
    if (!(await page.evaluate(inside))) {
      found.push(`${where} Tab leaves it`);
      break;
    }
  }
  await page.press('Escape');
  await sleep(150);
  if (await page.evaluate(`Boolean(document.querySelector('[role="dialog"]'))`)) return [...found, `${where} Escape does not close it`];
  // The same button, or its successor if the step behind the dialog was drawn anew.
  if (!(await page.evaluate(`document.activeElement?.tagName === 'BUTTON' && document.activeElement.innerText.trim() === ${JSON.stringify(label)}`))) found.push(`${where} closing it leaves focus on ${await page.evaluate('window.qa014.describe(document.activeElement)')}`);
  return found;
}

// WEB-062 (ADR-0141): a build of the online judge demo must ask for a session before it draws a page. Reads the export and fails
// when any page but those of NO_DATA is drawn without the check (DemoGate in app/src/demo/DemoArea.tsx), or a page of
// web/app/demo-pages.json was not built.
// Every other build passes untouched. The check keeps the screen; the service alone keeps the data.
// Usage: node check-demo-gate.mjs <outDir>
import { existsSync, readdirSync, readFileSync, realpathSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

/** The pages that hold nothing of a company, by their path in the export: the way in, the pages that show the theme and "not found". */
const NO_DATA = new Set(['', '404', '_not-found', 'demo', 'design-system', 'login', 'login/preview', 'preview', 'reset-password', 'reset-password/confirm']);
const LIST = join(dirname(fileURLToPath(import.meta.url)), '../app/demo-pages.json');

const pagesIn = (dir) =>
  readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? pagesIn(join(dir, e.name)) : e.name === 'index.html' ? [join(dir, e.name)] : []));

/** What is wrong with the export, one line for each page; none for a build that is not the demo. */
export function openPages(out, { demo, list }) {
  if (!demo) return [];
  const missing = list.filter((p) => p.ready && p.group !== null && !existsSync(join(out, p.path))).map((p) => `/${p.path}/: no page was built`);
  const open = pagesIn(out)
    .filter((file) => !NO_DATA.has(relative(out, dirname(file))))
    // Before the browser asked for the session a page holds the check's own mark and nothing of the frame around the pages.
    .filter((file) => {
      const html = readFileSync(file, 'utf8').replace(/<script\b[\s\S]*?<\/script\s*>/gi, '');
      return !html.includes('data-demo-gate="loading"') || html.includes('id="app-nav"');
    })
    .map((file) => `/${relative(out, file)}: drawn without the check of the session`);
  return [...missing, ...open];
}

if (process.argv[1] && realpathSync(process.argv[1]) === realpathSync(fileURLToPath(import.meta.url))) {
  const demo = process.env.NEXT_PUBLIC_DEMO_ONLINE === '1';
  const wrong = openPages(process.argv[2] ?? 'out', { demo, list: JSON.parse(readFileSync(LIST, 'utf8')) });
  for (const line of wrong) console.error(line);
  if (wrong.length) {
    console.error('check-demo-gate: a demo build without the check of the session must not go online (WEB-062).');
    process.exit(1);
  }
  console.log(`check-demo-gate: ${demo ? 'every page asks for the session first' : 'not a build of the demo'}`);
}

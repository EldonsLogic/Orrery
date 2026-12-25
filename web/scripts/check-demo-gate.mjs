// WEB-062 (ADR-0141): a build of the online judge demo must ask for a session before it draws a page. Reads the export and fails
// when a page of web/app/demo-pages.json that needs a session is drawn without the check (DemoGate in app/src/demo/DemoArea.tsx).
// Every other build passes untouched. The check keeps the screen; the service alone keeps the data.
// Usage: node check-demo-gate.mjs <outDir>
import { existsSync, readdirSync, readFileSync, realpathSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const LIST = join(dirname(fileURLToPath(import.meta.url)), '../app/demo-pages.json');

const pagesIn = (dir) =>
  readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? pagesIn(join(dir, e.name)) : e.name === 'index.html' ? [join(dir, e.name)] : []));

/** What is wrong with the export, one line for each page; none for a build that is not the demo. */
export function openPages(out, { demo, list }) {
  if (!demo) return [];
  return list.filter((p) => p.ready && p.group !== null).flatMap(({ path }) => {
    const dir = join(out, path);
    if (!existsSync(dir)) return [`/${path}/: no page was built`];
    return pagesIn(dir)
      // Before the browser asked for the session a page holds the check's own mark and nothing of the frame around the pages.
      .filter((file) => {
        const html = readFileSync(file, 'utf8').replace(/<script\b[\s\S]*?<\/script\s*>/gi, '');
        return !html.includes('data-demo-gate="loading"') || html.includes('id="app-nav"');
      })
      .map((file) => `/${relative(out, file)}: drawn without the check of the session`);
  });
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

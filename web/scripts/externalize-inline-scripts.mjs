// WEB-053: lets a static Next export run under an enforced script-src with no 'unsafe-inline'. Next emits per-page
// inline scripts (the RSC payload `self.__next_f.push(...)`, the Turbopack chunk list), too many and too varied to hash
// in one header. This post-build step moves each inline classic script into a same-origin file named by its content
// hash (/_next/static/inline/<sha256>.js, covered by 'self') and leaves a `<script src>` in the same place.
// Next writes the page data as many small neighbouring scripts, so a run of them (nothing but white space between,
// no attributes) shares one file, in document order: one request instead of one per script.
// Semantics kept: a parser-inserted external script with no async/defer runs synchronously in document order, as the
// inline one did; its other attributes (id) stay. A joined run is one script to the browser, unlike the originals: it
// is parsed once, so a syntax error or a repeated top-level `let`/`const` stops all of it; an error thrown by one part
// stops the parts after it; a "use strict" at the start of the first part applies to all, and one at the start of a
// later part no longer applies; and `function` and `var` declarations are hoisted over the whole run. This suits the
// framework's page-data pushes; a hand-written inline script that relies on being separate needs other content between
// it and its neighbours, or an attribute that survives this step (`async`, `defer` and `integrity` are dropped, so
// they do not keep it apart). Scripts whose hash the enforced CSP already lists (the theme boot script in <head>) stay
// inline, so first paint needs no extra request. Data blocks (application/ld+json), modules,
// import maps and speculation rules are left alone; check-export-csp.mjs fails the build if any of them needs a hash.
// Idempotent. Usage: node externalize-inline-scripts.mjs <outDir> <vercel.json>
import { createHash } from 'node:crypto';
import { mkdirSync, readFileSync, realpathSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { ATTR_RE, cspHash, HTML_WS, htmlFiles, inlineScripts, isClassicType, parsePolicy, policyFor, urlPathOf } from './check-export-csp.mjs';

export const INLINE_DIR = '_next/static/inline';

// async/defer would change when the moved script runs (inline scripts ignore them); integrity is ignored inline but
// enforced on an external script.
const DROP = new Set(['async', 'defer', 'integrity']);
const SPACED_ATTR_RE = new RegExp(`[${HTML_WS}]*${ATTR_RE.source}`, 'g');
const ONLY_SPACE_RE = new RegExp(`^[${HTML_WS}]*$`);

/** Rewrites one page. Returns the new html and the files to write ({ name, text }). Pure. */
export function externalizePage(html, keepHashes) {
  const runs = [];
  for (const s of inlineScripts(html)) {
    // SVG ignores `src`, so an <svg> script stays inline and check-export-csp.mjs fails the build on it.
    if (s.svg || !isClassicType(s.attrs) || keepHashes.has(cspHash(s.text))) continue;
    const attrs = s.rawAttrs.replace(SPACED_ATTR_RE, (m, name) => (DROP.has(name.toLowerCase()) ? '' : m));
    const run = runs.at(-1);
    const end = s.index + s.length;
    if (run && !run.attrs.trim() && !attrs.trim() && ONLY_SPACE_RE.test(html.slice(run.end, s.index))) {
      run.texts.push(s.text);
      run.end = end;
    } else runs.push({ index: s.index, end, attrs, texts: [s.text] });
  }
  const files = new Map();
  let out = '';
  let last = 0;
  for (const run of runs) {
    // The `;` keeps a script that starts with `(` from calling the result of the one before it.
    const text = run.texts.join('\n;\n');
    const name = `${createHash('sha256').update(text, 'utf8').digest('hex').slice(0, 32)}.js`;
    files.set(name, text);
    out += `${html.slice(last, run.index)}<script src="/${INLINE_DIR}/${name}"${run.attrs}></script>`;
    last = run.end;
  }
  return { html: out + html.slice(last), files: [...files].map(([name, text]) => ({ name, text })) };
}

export function externalizeExport(outDir, vercelPath) {
  const vercel = JSON.parse(readFileSync(vercelPath, 'utf8'));
  const dir = join(outDir, INLINE_DIR);
  mkdirSync(dir, { recursive: true });
  let pages = 0;
  const written = new Set();
  for (const f of htmlFiles(outDir)) {
    const policy = policyFor(vercel, urlPathOf(outDir, f)) ?? '';
    const d = parsePolicy(policy);
    const keep = new Set((d.get('script-src') ?? d.get('default-src') ?? []).filter((s) => s.startsWith("'sha256-")));
    const before = readFileSync(f, 'utf8');
    const { html, files } = externalizePage(before, keep);
    for (const { name, text } of files) {
      if (!written.has(name)) writeFileSync(join(dir, name), text);
      written.add(name);
    }
    if (html !== before) {
      writeFileSync(f, html);
      pages++;
    }
  }
  return { pages, files: written.size };
}

if (process.argv[1] && realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const [outDir, vercelPath] = process.argv.slice(2).map((p) => resolve(p));
  if (!outDir || !vercelPath) {
    console.error('usage: externalize-inline-scripts.mjs <outDir> <vercel.json>');
    process.exit(2);
  }
  const { pages, files } = externalizeExport(outDir, vercelPath);
  console.log(`externalize-inline-scripts: ${pages} pages rewritten, ${files} script files in /${INLINE_DIR}/`);
}

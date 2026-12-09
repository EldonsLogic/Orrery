// Build-time check for a static export: fails when a page shows markup as text, such as "<bdi>Seshna</bdi>" printed
// literally in a heading because copy with <bdi> was rendered as a plain string instead of through <Rich>.
// Scans every .html (text and attribute values; script and style bodies are not page text).
// Usage: node check-export-escaped-tags.mjs <outDir>
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const CODE_RE = /<(script|style)\b[^>]*>[\s\S]*?<\/\1\s*>/gi;
const ESCAPED_TAG_RE = /&lt;\/?[a-z][a-z0-9-]*(?:\s[^<>]*?)?&gt;/gi;

/** Escaped tag text (e.g. "&lt;bdi&gt;") a reader would see on the page. */
export const escapedTags = (html) => [...html.replace(CODE_RE, '').matchAll(ESCAPED_TAG_RE)].map((m) => m[0]);

function htmlFiles(dir) {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) return htmlFiles(p);
    return name.endsWith('.html') ? [p] : [];
  });
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const outDir = process.argv[2] && resolve(process.argv[2]);
  if (!outDir) {
    console.error('usage: node check-export-escaped-tags.mjs <outDir>');
    process.exit(2);
  }
  const pages = htmlFiles(outDir);
  const problems = pages.flatMap((f) => {
    const hits = escapedTags(readFileSync(f, 'utf8'));
    return hits.length ? [`${relative(outDir, f).split(sep).join('/')}: ${hits.join(' ')}`] : [];
  });
  if (problems.length) {
    console.error(`check-export-escaped-tags: ${problems.length} page(s) show tag text; render copy with <Rich>:\n${problems.join('\n')}`);
    process.exit(1);
  }
  console.log(`check-export-escaped-tags: ${pages.length} pages, no tag shown as text`);
}

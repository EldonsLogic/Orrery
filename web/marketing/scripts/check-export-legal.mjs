// After `next build`: nothing of a legal page that is not live may be in the export (WEB-042). Looks for its folder, its
// address, its sentences in both languages (pages, scripts, data files, sitemaps) and the publishing status strings.
//   node scripts/check-export-legal.mjs out
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { CHECKED, DRAFT, LEGAL_SLUGS, legalFile, liveSlugs, ROOT } from './legal-gate.mjs';

const walk = (dir) => readdirSync(dir).flatMap((f) => {
  const p = join(dir, f);
  return statSync(p).isDirectory() ? walk(p) : [p];
});
const strings = (o) => (typeof o === 'string' ? [o] : o && typeof o === 'object' ? Object.values(o).flatMap(strings) : []);
const ENTITIES = { '&#x27;': "'", '&#39;': "'", '&quot;': '"', '&lt;': '<', '&gt;': '>', '&amp;': '&' };
const decode = (s) => s
  .replace(/\\u([0-9a-fA-F]{4})/g, (_, h) => String.fromCharCode(parseInt(h, 16)))
  .replace(/&#x27;|&#39;|&quot;|&lt;|&gt;|&amp;/g, (e) => ENTITIES[e]);
/** The plain runs of a sentence: markup and the assistant's name token split it, short runs say too little. */
const runs = (s) => s.split(/<[^>]*>|\{assistant\}/).map((x) => x.trim()).filter((x) => x.length >= 30);

/** A link to the legal hub itself, in either language, with or without the closing slash. */
const HUB_LINK = /\/(en|ar)\/legal\/?["'<?#\\]/;

/** Text the public pages carry on their own account; a legal page may repeat it (the demo form's consent line). */
function publicText(root) {
  const files = [...walk(join(root, 'content')), ...walk(join(root, 'messages'))]
    .filter((f) => f.endsWith('.json') && !f.includes(join('resources', 'legal')));
  return files.map((f) => decode(readFileSync(f, 'utf8'))).join('\n');
}

export function checkExport(out, root = ROOT) {
  const live = liveSlugs(root);
  // A live page is public text too: one page may repeat a sentence of a page that is still a draft.
  const shown = live.flatMap((s) => { const c = JSON.parse(legalFile(root, s)); return strings([c.en, c.ar]); });
  const elsewhere = [publicText(root), ...shown].join('\n');
  const needles = [[DRAFT, 'the draft status'], [CHECKED, 'the checked status']];
  const problems = [];
  for (const slug of LEGAL_SLUGS.filter((s) => !live.includes(s))) {
    for (const l of ['en', 'ar']) if (existsSync(join(out, l, 'legal', slug))) problems.push(`${l}/legal/${slug}: page of an unpublished draft`);
    needles.push([`/legal/${slug}`, `address of ${slug}`]);
    const copy = JSON.parse(legalFile(root, slug));
    for (const run of strings([copy.en, copy.ar]).flatMap(runs)) if (!elsewhere.includes(run)) needles.push([run, `text of ${slug}`]);
  }
  if (!live.length) for (const l of ['en', 'ar']) if (existsSync(join(out, l, 'legal'))) problems.push(`${l}/legal: hub without a live page`);
  for (const file of walk(out).filter((f) => /\.(html|txt|js|xml|json)$/.test(f))) {
    const text = decode(readFileSync(file, 'utf8'));
    for (const [needle, what] of needles) if (text.includes(needle)) problems.push(`${file.slice(out.length + 1)}: ${what}: "${needle.slice(0, 60)}"`);
    if (!live.length && HUB_LINK.test(text)) problems.push(`${file.slice(out.length + 1)}: link to the legal hub while no page is live`);
  }
  return problems;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const problems = checkExport(resolve(process.argv[2] ?? 'out'));
  if (problems.length) {
    console.error(`Unpublished legal drafts in the export:\n  ${problems.slice(0, 30).join('\n  ')}`);
    process.exit(1);
  }
  console.log('legal export check: no unpublished draft in the export');
}

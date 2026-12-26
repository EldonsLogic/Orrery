// The one rule for whether a legal page is published (WEB-042). content/legal-state.json is the page data. A page is live
// only when a founder set "published": true, "status" is "checked by a lawyer", "checked" says who and when and holds the
// SHA-256 of the page file the lawyer read, and the text has no open gap. Editing the file afterwards takes the page off
// until it is checked again. next.config.mjs passes the live list to the site; anything unreadable counts as not live.
//   node scripts/legal-gate.mjs privacy    prints the digest of content/resources/legal/privacy.json
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

export const LEGAL_SLUGS = ['terms', 'privacy', 'cookies', 'dpa', 'sub-processors', 'acceptable-use'];
export const DRAFT = 'draft, not checked by a lawyer';
export const CHECKED = 'checked by a lawyer';
export const ROOT = resolve(fileURLToPath(import.meta.url), '../..');

export const digest = (text) => createHash('sha256').update(text).digest('hex');
export const legalFile = (root, slug) => readFileSync(join(root, 'content/resources/legal', `${slug}.json`), 'utf8');

export function isLive(entry, text) {
  try {
    const { published, status, checked } = entry;
    if (published !== true || status !== CHECKED) return false;
    if (!checked.by?.trim() || !/^\d{4}-\d{2}-\d{2}$/.test(checked.date) || checked.sha256 !== digest(text)) return false;
    const copy = JSON.parse(text);
    return ['en', 'ar'].every((l) => copy[l].sections.length > 0 && copy[l].sections.every((s) => !('gap' in s)));
  } catch {
    return false;
  }
}

export function liveSlugs(root = ROOT) {
  try {
    const state = JSON.parse(readFileSync(join(root, 'content/legal-state.json'), 'utf8'));
    return LEGAL_SLUGS.filter((s) => isLive(state[s], legalFile(root, s)));
  } catch {
    return [];
  }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) console.log(digest(legalFile(ROOT, process.argv[2])));

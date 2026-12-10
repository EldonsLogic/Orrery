// BRD-015: the AI assistant's name is written once, in content/names.json. Copy says {assistant}; the loaders fill it in.
// The name is under trademark check (LEG-008, ADR-0082), so a rename must stay a one-line change.
import { readdirSync, readFileSync } from 'node:fs';
import { join, relative, resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import brand from '../../../../docs/brand/brand.json';
import names from '../../content/names.json';
import { messages } from '../i18n';
import { contentSlugs, readPageFile } from '../site/content';
import { homeCopy } from '../site/home';
import { ASSISTANT_TOKEN, named } from '../site/names';
import { readResource } from '../site/resources';
import { readToolsFile, toolsCopy } from '../site/tools/copy';

const ROOT = resolve(__dirname, '../..');
const CATALOGUE = 'content/names.json';
const SKIP_DIRS = new Set(['node_modules', '.next', 'out']);
const TEXT = /\.(json|[cm]?[jt]sx?|css|md|html|txt|svg|xml|webmanifest)$/;
const files = (dir: string): string[] => readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
  if (e.isDirectory()) return SKIP_DIRS.has(e.name) ? [] : files(join(dir, e.name));
  return TEXT.test(e.name) ? [relative(ROOT, join(dir, e.name))] : [];
});
// Letters only on either side: catches the name next to an escaped isolate (⁨...), skips Seshna, Seshat, SeshDemo.
const literal = new RegExp(`(?<![A-Za-z])${names.assistant}(?![A-Za-z])`);

describe('assistant name catalogue', () => {
  it('holds the name recorded in brand.json', () => {
    expect(names.assistant).toBe(brand.assistant.name);
  });

  it('is the only place in web/marketing that writes the name', () => {
    const all = files(ROOT);
    expect(all).toContain(CATALOGUE);
    const offenders = all.filter((f) => f !== CATALOGUE).flatMap((f) =>
      readFileSync(join(ROOT, f), 'utf8').split('\n').flatMap((line, i) => (literal.test(line) ? [`${f}:${i + 1}`] : [])));
    expect(offenders, `write ${ASSISTANT_TOKEN} instead of the name`).toEqual([]);
  });

  it('fills the token in nested strings and keeps bidi isolates around it', () => {
    expect(named({ a: ['<bdi>{assistant}</bdi>'], b: '⁨{assistant}⁩ {n}', c: 1 }))
      .toEqual({ a: [`<bdi>${names.assistant}</bdi>`], b: `⁨${names.assistant}⁩ {n}`, c: 1 });
  });

  it('leaves no token in anything a loader returns', () => {
    const resources = files(join(ROOT, 'content/resources')).map((f) => f.replace(/^content\/resources\//, '').replace(/\.json$/, ''));
    const loaded: Record<string, unknown> = {
      messages,
      homeEn: homeCopy('en'),
      homeAr: homeCopy('ar'),
      toolsFile: readToolsFile(),
      toolsEn: toolsCopy('en'),
      toolsAr: toolsCopy('ar'),
      ...Object.fromEntries(contentSlugs().map((s) => [`pages/${s}`, readPageFile(s)])),
      ...Object.fromEntries(resources.map((r) => [`resources/${r}`, readResource(r)])),
    };
    for (const [name, value] of Object.entries(loaded)) {
      expect(value, name).toBeDefined();
      expect(JSON.stringify(value), name).not.toContain(ASSISTANT_TOKEN);
    }
  });

  it('shows the name where the copy uses the token', () => {
    expect(messages.en.nav.steps.draft).toBe(`${names.assistant} drafts`);
    expect(JSON.stringify(readPageFile('sesh'))).toContain(`<bdi>${names.assistant}</bdi>`);
  });
});

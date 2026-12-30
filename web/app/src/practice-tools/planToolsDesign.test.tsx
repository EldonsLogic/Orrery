// @vitest-environment jsdom
// WEB-029: what the design pass settled on the demo pages "What Seshna may do", "Search" and "For your accountant".
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { messages } from '../i18n';
import buttons from '../ui/Button.module.css';
import fixture from './answers.fixture.json';
import { AccountantView } from './AccountantView';
import styles from './PlanTools.module.css';
import { RoleSearch } from './RoleSearch';
import { ToolList } from './ToolList';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const css = readFileSync(join(__dirname, 'PlanTools.module.css'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');

let root: Root | null = null;
afterEach(() => { act(() => root?.unmount()); root = null; document.body.innerHTML = ''; vi.unstubAllGlobals(); });
async function drawn(page: ReactNode, answer: unknown) {
  vi.stubGlobal('fetch', async () => Response.json(answer));
  const host = document.body.appendChild(document.createElement('main'));
  root = createRoot(host);
  await act(async () => root!.render(<NextIntlClientProvider locale="en" messages={messages.en} timeZone="UTC">{page}</NextIntlClientProvider>));
  await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
  return host;
}

describe('the plan pages of the demo (WEB-029)', () => {
  it('the search has one main button: the one that searches', async () => {
    const host = await drawn(<RoleSearch />, fixture.search.owner);
    expect([...host.querySelectorAll(`.${buttons.primary}`)].map((b) => b.textContent)).toEqual([messages.en.demoSearch.send]);
    const again = [...host.querySelectorAll('button')].at(-1)!;
    expect(again.className).toContain(buttons.secondary);
    expect(again.className).toContain(styles.again); // as wide as its words
  });
  it('the three figures and what is said about them stand in one block', async () => {
    const host = await drawn(<ToolList />, fixture.tools);
    const about = host.querySelector(`.${styles.about}`)!;
    expect(about.querySelectorAll('dl > div')).toHaveLength(3);
    expect(about.textContent).toContain(messages.en.demoTools.list);
    expect(css).toMatch(/\.about > dl \{[^}]*repeat\(3, minmax\(0, 1fr\)\)/); // three in a row, or one under another
  });
  it('a text of the accountant\'s page keeps the reading width, and its values lie on a surface', async () => {
    const host = await drawn(<AccountantView />, fixture.accountant);
    const texts = [...host.querySelectorAll('section > p')];
    expect(texts.length).toBeGreaterThan(0);
    for (const p of texts) expect(p.className).toContain(styles.text);
    expect(css).toMatch(/\.text \{[^}]*max-inline-size: var\(--measure\)/);
    expect(css).toMatch(/\.rows \{[^}]*background: var\(--color-surface\)/);
  });
  it('where there is room, the search is one row whose boxes are level, also with a message under the name', () => {
    const wide = css.match(/@container \(min-width: 42rem\) \{([\s\S]*?)\n\}/)![1]!;
    expect(wide).toMatch(/\.search \{\s*grid-template-columns: minmax\(0, 1fr\) minmax\(0, 1fr\) auto;\s*align-items: start;/);
    // one line lower for the hint the name has not, two for the button, which has no label either
    expect(wide).toMatch(/\.box \{\s*margin-block-start: calc\(var\(--text-small-line\) \+ var\(--space-unit\) \/ 2\);/);
    expect(wide).toMatch(/\.send \{\s*margin-block-start: calc\(2 \* var\(--text-small-line\) \+ var\(--space-unit\)\);/);
  });
  it('the button for the next role is as wide as its words, and a value list has an edge', () => {
    expect(css).toMatch(/\.again \{\s*align-self: flex-start;/);
    expect(css).toMatch(/\.rows \{\s*border: var\(--hairline\);\s*border-radius: var\(--radius-md\);/);
  });
  it('a link inside a message of Ask and Payment reminders keeps the colour of the message', () => {
    const ask = readFileSync(join(__dirname, '../components/practice/Ask.module.css'), 'utf8');
    // As weak as an element rule, so that the rule of the message (ui/Alert.module.css, `.body a`) wins.
    expect(ask).toMatch(/:where\(\.panel\) a \{\s*color: var\(--color-primary\);/);
    expect(ask).not.toMatch(/^\.panel a\b/m);
    expect(readFileSync(join(__dirname, '../ui/Alert.module.css'), 'utf8')).toMatch(/\.body a \{[^}]*color:/);
  });
  it('has no shadow and no size or colour of its own', () => {
    expect(css).not.toContain('box-shadow');
    expect(css).not.toMatch(/font-size:(?!\s*var\()|line-height:(?!\s*var\()/);
    expect(css).not.toMatch(/\bcolor:(?!\s*var\()/);
  });
});

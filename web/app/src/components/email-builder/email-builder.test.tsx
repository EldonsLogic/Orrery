import { readFileSync } from 'node:fs';
import type { ReactElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import { SessionProvider } from '../shell/SessionProvider';
import { describe, expect, it } from 'vitest';
import ar from '../../../messages/ar.json';
import en from '../../../messages/en.json';
import contract from '../../../../../contracts/examples/blueprint-modules-minimal.json';
import schema from '../../../../../contracts/blueprint.schema.json';
import { Builder } from './Builder';
import { EmailPreview } from './EmailPreview';
import { EmailLibrary } from './EmailScreens';
import {
  blockTypes, controlChars, dateProblem, gapAt, duplicateBlock, headerOk, hiddenChars, httpsPattern, issuesOf, linkOk, MAX_BLOCKS, moveItem, moveToGap, newBlock, saudiNow,
  resolveBlock, savedBlocks, sender, sendWindows, subjectTest, templates, textStyleList, timeInWindow, toneList, visibleChar,
  limits, type Block, type Variant,
} from './fixture';

const render = (locale: 'ar' | 'en', el: ReactElement) =>
  renderToStaticMarkup(
    <NextIntlClientProvider locale={locale} messages={{ marketing: (locale === 'ar' ? ar : en).marketing, emailBuilder: (locale === 'ar' ? ar : en).emailBuilder, shell: (locale === 'ar' ? ar : en).shell }} timeZone="UTC" onError={(e) => { throw e; }}>
      <SessionProvider>{el}</SessionProvider>
    </NextIntlClientProvider>,
  );
const offer = templates[0]!;
const variantOf = (lang: 'ar' | 'en') => offer.variants.find((v) => v.locale === lang)!;

describe('email fixture follows the BPL-066 contract', () => {
  const m = contract.modules.marketing;
  it('mirrors the example template, saved block, sender, send window and subject test', () => {
    const [example] = m.emailTemplates;
    expect(offer).toEqual({ id: example!.id, labels: example!.labels, category: example!.category, variants: example!.variants });
    expect(savedBlocks).toEqual(m.emailBlocks);
    expect(sender).toEqual(m.channels.email.sender);
    expect(sendWindows).toEqual(m.channels.email.sendWindows);
    const test = m.abTests[0]!;
    expect(subjectTest).toEqual({
      subjects: test.variants.map((v) => v.subject),
      templateId: test.templateId, testAudiencePercent: test.testAudiencePercent, variants: test.variants.length,
      metric: test.winnerRule.metric, decideAfterHours: test.winnerRule.decideAfterHours,
    });
  });
  it('uses the schema block types, tones, text styles and patterns', () => {
    const d = schema.$defs;
    expect([...toneList].sort()).toEqual([...d.emailTone.enum].sort());
    expect([...textStyleList].sort()).toEqual([...d.emailTextStyle.enum].sort());
    const types = d.emailBlock.oneOf.map((o) => o.properties.type.const).filter((x) => x !== 'saved');
    expect([...blockTypes].sort()).toEqual(types.sort());
    expect(httpsPattern).toBe(d.httpsLink.pattern);
    expect(controlChars).toBe(d.noControlChars.not.pattern);
    expect(hiddenChars).toBe(d.headerText.not.pattern);
    expect(visibleChar).toBe(d.headerText.pattern);
  });
  it('uses the schema length limits', () => {
    const d = schema.$defs;
    const [text, image, button] = d.emailBlock.oneOf;
    const v = d.emailTemplateVariant.properties;
    expect(limits).toEqual({
      text: text!.properties.text!.maxLength,
      alt: image!.properties.alt!.maxLength,
      label: button!.properties.label!.maxLength,
      link: d.httpsLink.maxLength,
      subject: v.subject.maxLength,
      preheader: v.preheader.maxLength,
      plainText: v.plainText.maxLength,
    });
    expect(MAX_BLOCKS).toBe(v.blocks.maxItems);
  });
  it('has both languages with the matching direction, and nothing that would stop a send', () => {
    for (const t of templates) {
      expect(t.variants.map((v) => [v.locale, v.direction])).toEqual([['ar', 'rtl'], ['en', 'ltr']]);
      expect(t.variants.flatMap(issuesOf)).toEqual([]);
      for (const v of t.variants) for (const b of v.blocks) expect(resolveBlock(b, v.locale)).toBeDefined();
    }
  });
});

describe('editing rules', () => {
  it('moves a block and ignores a move off either end', () => {
    expect(moveItem(['a', 'b', 'c'], 0, 2)).toEqual(['b', 'c', 'a']);
    expect(moveItem(['a', 'b', 'c'], 2, 0)).toEqual(['c', 'a', 'b']);
    expect(moveItem(['a', 'b'], 0, -1)).toEqual(['a', 'b']);
    expect(moveItem(['a', 'b'], 1, 2)).toEqual(['a', 'b']);
  });
  it('gives each new block a free id and valid content', () => {
    for (const type of blockTypes) {
      for (const lang of ['ar', 'en'] as const) {
        const first = newBlock(type, [], lang);
        expect(newBlock(type, [first], lang).id).not.toBe(first.id);
        expect(issuesOf({ ...variantOf(lang), blocks: [first] })).toEqual([]);
      }
    }
  });
  it('takes the starting words of a new block from the messages of the email language', () => {
    for (const lang of ['ar', 'en'] as const) {
      const words = (lang === 'ar' ? ar : en).emailBuilder.newBlock;
      expect(newBlock('text', [], lang)).toMatchObject({ text: words.text });
      expect(newBlock('image', [], lang)).toMatchObject({ alt: words.alt });
      expect(newBlock('button', [], lang)).toMatchObject({ label: words.button });
    }
  });
  it('accepts only https links with an ASCII host and no hidden characters in headers', () => {
    expect(linkOk('https://example.com/a?b=1')).toBe(true);
    for (const bad of ['http://example.com', 'javascript:alert(1)', 'https://user@example.com', 'https://مثال.com', 'https://a.com/x y', 'https://a.com\n']) {
      expect(linkOk(bad), bad).toBe(false);
    }
    expect(headerOk('عرض هذا الشهر')).toBe(true);
    for (const bad of ['', '  ', 'a\nb', 'a‮b', 'a​b']) expect(headerOk(bad), JSON.stringify(bad)).toBe(false);
  });
  it('names every field that stops a send', () => {
    const broken: Variant = {
      ...variantOf('en'), subject: '', preheader: 'a\nb', plainText: ' ',
      blocks: [
        { id: 't', type: 'text', text: '' },
        { id: 'b', type: 'button', label: 'x'.repeat(61), href: 'http://a.com' },
      ],
    };
    expect(issuesOf(broken).map((i) => i.code)).toEqual(['subject', 'preheader', 'plainText', 'text', 'label', 'link']);
    expect(issuesOf({ ...broken, blocks: [] }).map((i) => i.code)).toContain('blocks');
  });
  it('refuses a past day, a Saudi weekend and an hour outside the window', () => {
    const now = saudiNow(new Date('2026-12-16T09:00:00Z'));
    expect(now).toEqual({ date: '2026-12-16', time: '12:00' });
    const plan = { segmentId: 's', country: 'SA' as const, date: '2026-12-17', time: '11:00' };
    expect(dateProblem(plan, now)).toBeUndefined();
    expect(dateProblem({ ...plan, date: '' }, now)).toBe('date');
    expect(dateProblem({ ...plan, date: '2026-12-15' }, now)).toBe('past');
    expect(dateProblem({ ...plan, date: '2026-12-16' }, now)).toBe('past');
    expect(dateProblem({ ...plan, date: '2026-12-18' }, now)).toBe('weekend');
    expect(dateProblem({ ...plan, date: '2026-12-19' }, now)).toBe('weekend');
    expect(timeInWindow(plan)).toBe(true);
    expect(timeInWindow({ ...plan, time: '20:01' })).toBe(false);
    expect(timeInWindow({ ...plan, time: '09:59' })).toBe(false);
  });
  it('drops into the gap under the pointer, between rows and at the end', () => {
    expect([0, 10, 25, 40].map((y) => gapAt([5, 20, 35], y))).toEqual([0, 1, 2, 3]);
    expect(moveToGap(['a', 'b', 'c'], 0, 2)).toEqual(['b', 'a', 'c']);
    expect(moveToGap(['a', 'b', 'c'], 0, 3)).toEqual(['b', 'c', 'a']);
    expect(moveToGap(['a', 'b', 'c'], 2, 0)).toEqual(['c', 'a', 'b']);
    expect(moveToGap(['a', 'b', 'c'], 1, 1)).toEqual(['a', 'b', 'c']);
    expect(moveToGap(['a', 'b', 'c'], 1, 2)).toEqual(['a', 'b', 'c']);
  });
});

describe.each(['en', 'ar'] as const)('email screens (%s)', (ui) => {
  const t = (ui === 'ar' ? ar : en).emailBuilder;
  it('shows nothing to a role without access', () => {
    const out = render(ui, <EmailLibrary allowed={false} rows={templates} />);
    expect(out).toContain(t.denied);
    expect(out).not.toContain(offer.labels[ui]);
  });
  it('lists templates with a link to each builder', () => {
    const out = render(ui, <EmailLibrary allowed rows={templates} />);
    for (const tpl of templates) expect(out).toMatch(new RegExp(`href="/marketing/email/${tpl.id}/?"`));
  });
  it.each(['ar', 'en'] as const)('previews the %s email in its own language and direction, with the platform blocks last', (mail) => {
    const out = render(ui, <EmailPreview variant={variantOf(mail)} device="phone" label={t.preview} />);
    expect(out).toContain(`dir="${mail === 'ar' ? 'rtl' : 'ltr'}" lang="${mail}"`);
    expect(out).toContain((mail === 'ar' ? ar : en).emailBuilder.platform.unsubscribe);
    expect(out).toContain(sender.postalAddress[mail]);
    expect(out.indexOf('data-fixed="unsubscribe"')).toBeGreaterThan(out.lastIndexOf('data-block='));
    expect(out.indexOf('data-fixed="footer"')).toBeGreaterThan(out.indexOf('data-fixed="unsubscribe"'));
  });
  it('renders tenant text as text', () => {
    const v: Variant = { ...variantOf('en'), subject: '<img src=x>', blocks: [{ id: 't', type: 'text', text: '<script>alert(1)</script>' }] };
    const out = render(ui, <EmailPreview variant={v} device="desktop" label="p" />);
    expect(out).not.toContain('<script>');
    expect(out).not.toContain('<img');
    expect(out).toContain('&lt;script&gt;');
  });
  it('opens the builder with a keyboard way to reorder and no send control', () => {
    const out = render(ui, <Builder initial={offer} userName="Sample Person" roleIds={['owner']} />);
    expect(out).toContain('aria-label="' + t.blocks.up.replace('{name}', ''));
    expect(out).toContain('draggable="true"');
    expect(out).not.toContain(t.send.request);
  });
  it('says whose address a test goes to, also where the person has no name to show', () => {
    for (const name of ['Sample Person', '']) {
      const out = render(ui, <Builder initial={offer} userName={name} roleIds={['owner']} initialStep="send" />).replace(/<[^>]+>/g, '');
      expect(out).toContain(name ? t.test.about.replace('<name></name>', name) : t.test.aboutYou);
    }
  });
  it('asks for approval and never offers to send; the test goes to the user only', () => {
    const out = render(ui, <Builder initial={offer} userName="Sample Person" roleIds={['owner']} initialStep="send" />);
    const buttons = [...out.matchAll(/<button[^>]*>(.*?)<\/button>/g)].map((m) => m[1]!.replace(/<[^>]+>/g, ''));
    expect(buttons).toContain(t.send.request);
    expect(buttons).toContain(t.test.button);
    expect(buttons.filter((b) => /^(Send|إرسال)$/.test(b))).toEqual([]);
    expect(out).not.toMatch(/type="email"/);
    expect(out).toContain('<bdi>Sample Person</bdi>');
    // Nothing chosen yet, so the request is disabled and says why.
    expect(out).toMatch(/<button[^>]*disabled=""[^>]*aria-describedby="send-missing"/);
    expect(out).toContain(t.send.missing.segment);
  });
});

describe('duplicateBlock', () => {
  const list: Block[] = [
    { id: 'text_1', type: 'text', text: 'Hello', textStyle: 'body', tone: 'text' },
    { id: 'text_2', type: 'divider' },
  ];
  it('puts a copy with a fresh id right after the original', () => {
    const out = duplicateBlock(list, 0);
    expect(out.map((b) => b.id)).toEqual(['text_1', 'text_3', 'text_2']);
    expect(out[1]).toMatchObject({ type: 'text', text: 'Hello' });
    expect(out[0]).not.toBe(out[1]);
  });
  it('copies nested data instead of sharing it', () => {
    const prod: Block[] = [{ id: 'product_1', type: 'product', entity: 'item', fields: ['item_name'] }];
    const out = duplicateBlock(prod, 0);
    (out[1] as { fields: string[] }).fields.push('x');
    expect((out[0] as { fields: string[] }).fields).toEqual(['item_name']);
  });
  it('changes nothing at the limit or out of range', () => {
    const full = Array.from({ length: MAX_BLOCKS }, (_, i): Block => ({ id: `divider_${i + 1}`, type: 'divider' }));
    expect(duplicateBlock(full, 0)).toHaveLength(MAX_BLOCKS);
    expect(duplicateBlock(list, 5)).toEqual(list);
  });
});

// jsdom does not apply CSS modules, so the preview's line heights are checked in the source against the tokens.
describe('preview line heights follow the email language, not the screen language', () => {
  const read = (path: string) => readFileSync(new URL(path, import.meta.url), 'utf8');
  const css = read('./EmailBuilder.module.css');
  const latin = /:root \{([\s\S]*?)\n\}/.exec(read('../../../../../docs/brand/tokens/tokens.css'))![1]!;
  const styleNames = ['display', 'h1', 'h2', 'body', 'caption'];
  it('gives Arabic line heights to Arabic text only', () => {
    for (const s of styleNames) {
      expect(css).toContain(`.ts_${s}:lang(ar) {`);
      expect(css).not.toContain(`:lang(ar) .ts_${s}`);
    }
  });
  it('takes the line height from the direction of the email itself', () => {
    expect(/\n\.mail \{([^}]*)\}/.exec(css)![1]).toContain('line-height: var(--text-body-line);');
  });
  it('puts the Latin line heights back on an English email', () => {
    const block = /\.mail:lang\(en\) \{([^}]*)\}/.exec(css)?.[1] ?? '';
    for (const s of [...styleNames, 'small']) {
      const value = new RegExp(`--text-${s}-line: ([^;]+);`).exec(latin)![1];
      expect(block).toContain(`--text-${s}-line: ${value};`);
    }
  });
});

describe('touch targets', () => {
  it('lets the tools of a block row take a second line on touch, so the name stays readable', () => {
    const css = readFileSync(new URL('./EmailBuilder.module.css', import.meta.url), 'utf8');
    const block = css.slice(css.indexOf('@media (pointer: coarse)'));
    expect(block).toMatch(/\.row \{\s*flex-wrap: wrap;/);
    expect(block).toMatch(/\.rowName \{\s*flex-basis: calc/);
  });
  it('sizes every builder control for touch, after the rules that size it for a mouse', () => {
    const css = readFileSync(new URL('./EmailBuilder.module.css', import.meta.url), 'utf8');
    const at = css.indexOf('@media (pointer: coarse)');
    const block = css.slice(at, css.indexOf('\n}', at));
    for (const name of ['.segment', '.rowName', '.tool', '.chip', '.fix']) {
      expect(block).toContain(name);
      expect(at, name).toBeGreaterThan(css.indexOf(`\n${name} {`));
    }
  });
});

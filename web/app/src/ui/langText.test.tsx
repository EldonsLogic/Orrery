// QA-014 A-11 (lang on table values) and A-10 (the diagram's name says what it is and where the text version is).
import { describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../i18n';
import { fixtureData } from '../records/fixture/rows';
import { CellView } from '../components/records/Cells';
import { ExportDialog } from '../components/records/ExportDialog';
import { LangText } from './LangText';

const html = (node: React.ReactElement) => renderToString(node);

describe('LangText', () => {
  it('marks Arabic only and Latin only text with its language, isolated', () => {
    expect(html(<LangText text="شركة النور" />)).toBe('<bdi lang="ar">شركة النور</bdi>');
    expect(html(<LangText text="Sample Trading" />)).toBe('<bdi lang="en">Sample Trading</bdi>');
  });
  it('lets mixed text and digits inherit the page language, isolated all the same', () => {
    for (const s of ['شركة ABC', '12345', '']) expect(html(<LangText text={s} />)).toBe(`<bdi>${s}</bdi>`);
  });
});

describe('record tables carry the language of their values', () => {
  it('text and link cells', () => {
    expect(html(<CellView cell={{ columnId: 'c', kind: 'text', text: 'شركة النور' }} />)).toBe('<bdi lang="ar">شركة النور</bdi>');
    const link = html(<CellView cell={{ columnId: 'c', kind: 'link', text: 'Sample Trading', href: '/x/' }} />);
    expect(link).toMatch(/<a [^>]*href="\/x\/"[^>]*><bdi lang="en">Sample Trading<\/bdi><\/a>/);
    expect(html(<CellView plain cell={{ columnId: 'c', kind: 'link', text: 'Sample Trading', href: '/x/' }} />)).toBe('<bdi lang="en">Sample Trading</bdi>');
  });
  it('leaves figures and dates unmarked', () => {
    const day = html(<NextIntlClientProvider locale="ar" messages={messages.ar}><CellView cell={{ columnId: 'c', kind: 'date', text: '2026-01-01' }} /></NextIntlClientProvider>);
    expect(day).toContain('dateTime="2026-01-01"');
    expect(day).not.toContain('lang=');
    expect(html(<CellView cell={{ columnId: 'c', kind: 'number', text: '12' }} />)).not.toContain('lang=');
  });
  it('export preview', () => {
    const out = html(
      <NextIntlClientProvider locale="en" messages={messages.en}>
        <ExportDialog data={fixtureData} entityId="customer" caller={{ roleIds: ['owner'] }} />
      </NextIntlClientProvider>,
    );
    expect(out).toMatch(/<t[dh][^>]*><bdi lang="(?:ar|en)">/);
  });
});

describe('flow diagram accessible name (A-10)', () => {
  it.each([
    ['en', 'Visual diagram', 'list that follows'],
    ['ar', 'رسم توضيحي', 'القائمة التالية'],
  ] as const)('says it is a visual diagram and points to the step list (%s)', (locale, kind, where) => {
    const label = messages[locale].blueprint.flows.diagram;
    expect(label).toContain('{name}');
    expect(label).toContain(kind);
    expect(label).toContain(where);
  });
});

// @vitest-environment jsdom
// QA-014: automated axe-core run (WCAG 2 A and AA tags) on real screens in LTR and RTL. Server-render each screen, load it into jsdom, run axe.
// jsdom has no layout or paint, so colour contrast and anything needing geometry is not covered here (see docs/specs/qa-014-accessibility-audit.md).
import { describe, expect, it } from 'vitest';
import axe from 'axe-core';
import { renderToString } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import type { ReactElement } from 'react';
import { directionOf, messages, type Locale } from '../i18n';
import { LoginForm } from '../components/auth/LoginForm';
import { ResetRequestForm } from '../components/auth/ResetRequestForm';
import { ResetConfirmForm } from '../components/auth/ResetConfirmForm';
import { Providers } from '../components/Providers';
import { Preview } from '../components/Preview';
import { DepartmentsMessages, HomeView } from '../components/departments/DepartmentsView';
import { fixtureHomes } from '../departments/fixture';

const screens: [string, (locale: Locale) => ReactElement][] = [
  ['login', () => <LoginForm />],
  ['reset request', () => <ResetRequestForm />],
  ['reset confirm', () => <ResetConfirmForm />],
  ['component preview', (l) => <Providers initialLocale={l}><Preview /></Providers>],
  ...fixtureHomes.map((h): [string, (locale: Locale) => ReactElement] => [`department ${h.id}`, () => <DepartmentsMessages><HomeView home={h} linkable={['sales_order', 'sales_invoice', 'customer', 'item']} /></DepartmentsMessages>]),
];

const run = async (locale: Locale, node: ReactElement) => {
  const html = renderToString(
    <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
      {node}
    </NextIntlClientProvider>,
  );
  document.documentElement.lang = locale;
  document.documentElement.dir = directionOf(locale);
  document.title = 'Seshna';
  document.body.innerHTML = `<main>${html}</main>`;
  return axe.run(document.body, {
    runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] },
    rules: { 'color-contrast': { enabled: false }, region: { enabled: false } },
  });
};

describe.each(['ar', 'en'] as const)('axe on real screens in %s', (locale) => {
  it.each(screens)('%s has no violations', async (_n, make) => {
    const res = await run(locale, make(locale));
    // an empty or wrong-language render must not pass: content is present, preview shows its title in the run's language, axe applied rules
    expect(document.querySelector('form, h1, h2, h3')).not.toBeNull();
    expect(res.passes.length).toBeGreaterThan(3);
    if (_n === 'component preview') expect(document.body.textContent).toContain(messages[locale].preview.components.datePicker.title);
    expect(res.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).join(' | ')}`)).toEqual([]);
  });
});

it('catches a real violation (control: an input with no label)', async () => {
  const res = await run('en', <input type="text" />);
  expect(res.violations.map((v) => v.id)).toContain('label');
});

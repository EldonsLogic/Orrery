import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import type { ReactElement } from 'react';
import { messages, type Locale } from '../../i18n';
import { Providers } from '../Providers';
import { BrandedLogin } from '../login/BrandedLogin';
import { LoginForm } from './LoginForm';
import { ResetRequestForm } from './ResetRequestForm';
import { ResetConfirmForm } from './ResetConfirmForm';
import { ErrorView } from './ErrorView';
import fixture from '../login/fixture.json';
import type { TenantBranding } from '../login/branding';

/** WEB-029 design pass on the signed-out screens: language switch, platform brand, status icons. */
const bare = (locale: Locale, node: ReactElement) =>
  renderToString(
    <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
      {node}
    </NextIntlClientProvider>,
  );
const lockup = <span data-testid="lockup" />;

describe('signed-out screens design', () => {
  it.each([
    ['login', <LoginForm key="l" />],
    ['reset', <ResetRequestForm key="r" />],
    ['confirm', <ResetConfirmForm key="c" />],
    ['not found', <ErrorView key="e" kind="notFound" />],
  ])('%s offers the language switch inside the app, after the card', (_name, node) => {
    const out = renderToString(<Providers>{node}</Providers>);
    expect(out).toContain(`aria-label="${messages.ar.shell.language.label}"`);
    expect(out).toContain('aria-pressed="true"');
    expect(out.indexOf('aria-pressed')).toBeGreaterThan(out.indexOf('id="auth-title"'));
  });

  it('stands alone without the app providers (global error): no switch, no crash', () => {
    expect(bare('en', <ErrorView kind="global" />)).not.toContain('aria-pressed');
  });

  it('global error replaces the root layout, so it loads the styles the card reads', () => {
    const src = readFileSync(join(__dirname, '../../app/global-error.tsx'), 'utf8');
    for (const css of ['foundation.css', 'mobile.css', 'fonts.css']) expect(src).toContain(`../styles/${css}`);
  });

  it.each(['en', 'ar'] as const)('%s: reset screens show the brand they are given above the title', (locale) => {
    for (const node of [<ResetRequestForm key="r" brand={lockup} />, <ResetConfirmForm key="c" brand={lockup} />]) {
      const out = bare(locale, node);
      expect(out.indexOf('data-testid="lockup"')).toBeGreaterThan(-1);
      expect(out.indexOf('data-testid="lockup"')).toBeLessThan(out.indexOf('<h1'));
    }
  });

  it('login fallback shows the platform lockup in place of the icon and placeholder name', () => {
    const out = bare('en', <BrandedLogin initialBranding={null} platformBrand={lockup} />);
    expect(out).toContain('data-testid="lockup"');
    expect(out).not.toContain(messages.en.auth.login.platformName);
    expect(out).not.toContain('/icons/app-icon.svg');
  });

  it('a tenant login never shows the platform lockup', () => {
    const sample = fixture.tenants['sample-trading'] as TenantBranding;
    expect(bare('en', <BrandedLogin initialBranding={sample} platformBrand={lockup} />)).not.toContain('data-testid="lockup"');
  });

  it('status alerts carry an icon beside their label (RULES 40)', () => {
    for (const node of [
      <LoginForm key="1" initialResult={{ ok: false }} />,
      <ResetRequestForm key="2" initialResult={{ ok: true }} />,
      <ResetRequestForm key="3" initialResult={{ ok: false }} />,
      <ResetConfirmForm key="4" initialResult={{ ok: true }} />,
      <ResetConfirmForm key="5" initialResult={{ ok: false }} />,
    ])
      expect(bare('en', node)).toContain('data-icon=');
  });
});

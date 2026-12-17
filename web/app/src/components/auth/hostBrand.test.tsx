// @vitest-environment jsdom
// PR review finding: the Seshna lockup belongs to the untenanted host only, including while tenant branding loads or fails.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, type ReactElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { renderToString } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../../i18n';
import { BrandedLogin } from '../login/BrandedLogin';
import { PlatformOnly } from '../login/PlatformOnly';
import { tenantFromLocation } from '../login/host';

vi.mock('../login/host', () => ({ tenantFromLocation: vi.fn(() => null) }));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let host: HTMLElement | null = null;
afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  root = null;
  host = null;
  vi.mocked(tenantFromLocation).mockReturnValue(null);
});

const wrap = (node: ReactElement) => (
  <NextIntlClientProvider locale="en" messages={messages.en} timeZone="UTC">
    {node}
  </NextIntlClientProvider>
);
async function mount(node: ReactElement) {
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  await act(async () => root!.render(wrap(node)));
  return host.innerHTML;
}
const lockup = <span data-testid="lockup" />;
const neutral = messages.en.auth.login.platformName;

describe('platform lockup by host', () => {
  it('prebuilt HTML never carries the lockup', () => {
    expect(renderToString(wrap(<BrandedLogin platformBrand={lockup} />))).not.toContain('data-testid="lockup"');
    expect(renderToString(wrap(<PlatformOnly>{lockup}</PlatformOnly>))).not.toContain('data-testid="lockup"');
  });

  it('untenanted host: login and reset show it', async () => {
    const out = await mount(<BrandedLogin platformBrand={lockup} />);
    expect(out).toContain('data-testid="lockup"');
    expect(out).not.toContain(neutral);
  });

  it('untenanted host: the reset brand appears', async () => {
    expect(await mount(<PlatformOnly>{lockup}</PlatformOnly>)).toContain('data-testid="lockup"');
  });

  it.each([
    ['pending', () => new Promise<never>(() => {})],
    ['failed', () => Promise.reject(new Error('down'))],
    ['unknown', () => Promise.resolve(null)],
  ])('tenant host with %s branding: neutral fallback, no lockup', async (_name, load) => {
    vi.mocked(tenantFromLocation).mockReturnValue('sample-trading');
    const out = await mount(<BrandedLogin platformBrand={lockup} port={{ load }} />);
    expect(out).not.toContain('data-testid="lockup"');
    expect(out).toContain(neutral);
  });

  it('tenant host: reset screens show no brand block', async () => {
    vi.mocked(tenantFromLocation).mockReturnValue('sample-trading');
    expect(await mount(<PlatformOnly>{lockup}</PlatformOnly>)).toBe('');
  });
});

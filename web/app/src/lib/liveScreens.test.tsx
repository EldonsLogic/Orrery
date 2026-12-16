// @vitest-environment jsdom
// WEB-062: the screens switch on the flag, and a language change keeps the chat connection.
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { messages } from '../i18n';
import * as agui from '../chat/aguiPort';
import * as fixture from '../chat/fixture';
import { ChatView } from '../components/chat/ChatView';
import { BlueprintView } from '../components/blueprint/BlueprintView';
import { SessionProvider } from '../components/shell/SessionProvider';

vi.mock('next/navigation', () => ({ usePathname: () => '/chat/', useRouter: () => ({ push: () => {} }) }));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
window.scrollTo = () => {};
window.matchMedia = (() => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {} })) as unknown as typeof window.matchMedia;

const mount = async (ui: React.ReactElement) => {
  const el = document.createElement('div');
  const root = createRoot(el);
  const draw = (locale: 'en' | 'ar') =>
    act(async () =>
      root.render(
        <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC" onError={() => {}}>
          <SessionProvider>{ui}</SessionProvider>
        </NextIntlClientProvider>,
      ),
    );
  await draw('en');
  return { el, draw, done: () => act(async () => root.unmount()) };
};
const flagOn = () => {
  vi.stubEnv('NEXT_PUBLIC_SERVICES_URL', 'http://127.0.0.1:8766');
  vi.stubEnv('NEXT_PUBLIC_DEMO_TOKEN', ['synthetic', 'demo'].join('-'));
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{"status":"incomplete"}')));
};
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('chat', () => {
  it.each([false, true])('connects once across a language change (live: %s)', async (live) => {
    if (live) flagOn();
    const real = vi.spyOn(agui, 'createAguiPort');
    const fake = vi.spyOn(fixture, 'createFixturePort');
    const s = await mount(<ChatView />);
    await s.draw('ar');
    expect(real).toHaveBeenCalledTimes(live ? 1 : 0);
    expect(fake).toHaveBeenCalledTimes(live ? 0 : 1);
    if (live) expect(real.mock.calls[0]?.[0].locale?.()).toBe('ar');
    await s.done();
  });
});

describe('Blueprint', () => {
  it('shows the fixture when the flag is off and asks for the draft when it is on', async () => {
    const off = await mount(<BlueprintView />);
    expect(off.el.textContent).not.toContain(messages.en.blueprint.live.incomplete);
    expect(off.el.querySelectorAll('h2').length).toBeGreaterThan(3);
    await off.done();
    flagOn();
    const on = await mount(<BlueprintView />);
    expect(on.el.textContent).toContain(messages.en.blueprint.live.incomplete);
    await on.done();
  });
});

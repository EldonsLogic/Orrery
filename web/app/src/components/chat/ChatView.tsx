'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { createAguiPort, AGENT_STREAM_PATH } from '../../chat/aguiPort';
import { createFixturePort } from '../../chat/fixture';
import { demoToken, liveServices, onlineDemo } from '../../lib/live';
import { demoConversation, type DemoConversation } from '../../demo/api';
import { Alert } from '../../ui';
import { useSession } from '../shell/SessionProvider';
import { ChatError } from './Cards';
import { ChatScreen } from './ChatScreen';

/**
 * The /chat route body. Fixture port unless the live flag is set (WEB-062, `lib/live`); then the AG-UI client talks to the
 * local demo host and a failure shows as an error, never as fixture answers. A real session token is still Q-270.
 */
export function ChatView() {
  const { session } = useSession();
  const locale = useLocale();
  const td = useTranslations('demo');
  // One connection for the life of the screen: a language change must not drop a running reply or start a new thread.
  const localeRef = useRef(locale);
  localeRef.current = locale;
  const lastShown = useRef<string | undefined>(undefined);
  const port = useMemo(() => {
    const live = liveServices();
    if (live?.online) return createAguiPort({ url: AGENT_STREAM_PATH, lastShown: () => lastShown.current, locale: () => localeRef.current });
    return live ? createAguiPort({ url: `${live.url}${AGENT_STREAM_PATH}`, getToken: () => demoToken(live), locale: () => localeRef.current }) : createFixturePort();
  }, []);
  const online = onlineDemo();
  // Online, the page opens on the conversation so far, so a judge who comes back sees it and the question that is waiting.
  const [before, setBefore] = useState<DemoConversation | 'loading' | 'signed_out' | null>('loading');
  useEffect(() => {
    if (!online) return;
    const abort = new AbortController();
    void demoConversation(abort.signal).then((c) => {
      if (abort.signal.aborted) return;
      if (c && c !== 'signed_out') lastShown.current = c.thread;
      setBefore(c);
    });
    return () => abort.abort();
  }, [online]);
  if (session.status !== 'ready' || (online && before === 'loading')) return null;
  if (online && before === 'signed_out') return <><span hidden data-page-state="signed-out" /><ChatError code={before} demo /></>;
  if (online && before === null) return <Alert tone="danger" title={td('error')}><span hidden data-page-state="error" /></Alert>; // an empty chat would look like lost words
  return <ChatScreen port={port} roles={session.claims.roles} demo={online && before && typeof before === 'object' ? before : undefined} />;
}

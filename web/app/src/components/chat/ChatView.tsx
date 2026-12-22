'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { useLocale } from 'next-intl';
import { createAguiPort, AGENT_STREAM_PATH } from '../../chat/aguiPort';
import { createFixturePort } from '../../chat/fixture';
import { demoToken, liveServices, onlineDemo } from '../../lib/live';
import { demoSession } from '../../demo/api';
import { useSession } from '../shell/SessionProvider';
import { ChatScreen } from './ChatScreen';

/**
 * The /chat route body. Fixture port unless the live flag is set (WEB-062, `lib/live`); then the AG-UI client talks to the
 * local demo host and a failure shows as an error, never as fixture answers. A real session token is still Q-270.
 */
export function ChatView() {
  const { session } = useSession();
  const locale = useLocale();
  // One connection for the life of the screen: a language change must not drop a running reply or start a new thread.
  const localeRef = useRef(locale);
  localeRef.current = locale;
  const port = useMemo(() => {
    const live = liveServices();
    if (live?.online) return createAguiPort({ url: AGENT_STREAM_PATH, locale: () => localeRef.current });
    return live ? createAguiPort({ url: `${live.url}${AGENT_STREAM_PATH}`, getToken: () => demoToken(live), locale: () => localeRef.current }) : createFixturePort();
  }, []);
  const online = onlineDemo();
  // Online, the page opens on Seshna's latest reply, so a judge who comes back sees the question that is waiting.
  const [opening, setOpening] = useState<string | null>(online ? null : '');
  useEffect(() => {
    if (!online) return;
    const abort = new AbortController();
    void demoSession(abort.signal).then((s) => !abort.signal.aborted && setOpening(s?.last ?? ''));
    return () => abort.abort();
  }, [online]);
  if (session.status !== 'ready' || opening === null) return null;
  return <ChatScreen port={port} roles={session.claims.roles} demo={online ? { opening } : undefined} />;
}

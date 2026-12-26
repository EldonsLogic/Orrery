'use client';

// Host side of the inbox: the caller comes from the session claims, as on the record screens.
import { useLocale, useTranslations } from 'next-intl';
import { callerOf } from '../../lib/session';
import { useSession } from '../shell/SessionProvider';
import { Spinner } from '../../ui';
import { maySee, sampleFor } from './fixture';
import { ConversationList, Thread } from './InboxViews';

export function InboxScreen({ id }: { id?: string }) {
  const { session } = useSession();
  const t = useTranslations('inbox');
  const { conversations } = sampleFor(useLocale());
  if (session.status !== 'ready') return <Spinner label={t('loading')} />;
  const allowed = maySee(callerOf(session.claims).roleIds);
  return id ? <Thread allowed={allowed} id={id} /> : <ConversationList allowed={allowed} rows={conversations} />;
}

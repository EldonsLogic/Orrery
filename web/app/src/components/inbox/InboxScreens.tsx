'use client';

// Host side of the inbox: the table of pages says who opens it (access/pages.ts).
import { useLocale, useTranslations } from 'next-intl';
import { useOpens, useSession } from '../shell/SessionProvider';
import { Spinner } from '../../ui';
import { sampleFor } from './fixture';
import { ConversationList, Thread } from './InboxViews';

export function InboxScreen({ id }: { id?: string }) {
  const { session } = useSession();
  const opens = useOpens();
  const t = useTranslations('inbox');
  const { conversations } = sampleFor(useLocale());
  if (session.status !== 'ready') return <Spinner label={t('loading')} />;
  const allowed = opens('/inbox/');
  return id ? <Thread allowed={allowed} id={id} /> : <ConversationList allowed={allowed} rows={conversations} />;
}

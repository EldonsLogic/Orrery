import { notFound } from 'next/navigation';
import { InboxScreen } from '../../../../components/inbox/InboxScreens';
import { conversations } from '../../../../components/inbox/fixture';

// Static export (ADR-0022): one page per fixture conversation.
export const dynamicParams = false;
export const generateStaticParams = () => conversations.map((c) => ({ id: c.conversationId }));

export default async function InboxThreadPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!conversations.some((c) => c.conversationId === id)) notFound();
  return <InboxScreen id={id} />;
}

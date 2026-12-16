import { notFound } from 'next/navigation';
import { EmailScreen } from '../../../../../components/email-builder/EmailScreens';
import { templates } from '../../../../../components/email-builder/fixture';

// Static export (ADR-0022): one page per fixture template.
export const dynamicParams = false;
export const generateStaticParams = () => templates.map((t) => ({ id: t.id }));

export default async function EmailBuilderPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!templates.some((t) => t.id === id)) notFound();
  return <EmailScreen id={id} />;
}

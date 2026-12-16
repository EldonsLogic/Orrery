import { notFound } from 'next/navigation';
import { CrmScreen } from '../../../../../components/crm/CrmScreens';
import { opportunities } from '../../../../../components/crm/fixture';

// Static export (ADR-0022): one page per fixture record.
export const dynamicParams = false;
export const generateStaticParams = () => opportunities.map((r) => ({ id: r.id }));

export default async function CrmOpportunityPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!opportunities.some((r) => r.id === id)) notFound();
  return <CrmScreen view="opportunity" id={id} />;
}

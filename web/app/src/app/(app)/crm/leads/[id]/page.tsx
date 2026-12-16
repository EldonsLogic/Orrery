import { notFound } from 'next/navigation';
import { CrmScreen } from '../../../../../components/crm/CrmScreens';
import { leads } from '../../../../../components/crm/fixture';

// Static export (ADR-0022): one page per fixture record.
export const dynamicParams = false;
export const generateStaticParams = () => leads.map((r) => ({ id: r.id }));

export default async function CrmLeadPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!leads.some((r) => r.id === id)) notFound();
  return <CrmScreen view="lead" id={id} />;
}

import { notFound } from 'next/navigation';
import { ManufacturingScreen } from '../../../../../components/manufacturing/ManufacturingScreens';
import { workOrders } from '../../../../../components/manufacturing/fixture';

// Static export (ADR-0022): one page per fixture record.
export const dynamicParams = false;
export const generateStaticParams = () => workOrders.map((r) => ({ id: r.id }));

export default async function ManufacturingWorkOrderPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!workOrders.some((r) => r.id === id)) notFound();
  return <ManufacturingScreen view="workOrder" id={id} />;
}

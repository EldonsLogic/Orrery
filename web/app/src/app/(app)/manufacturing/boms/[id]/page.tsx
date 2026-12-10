import { notFound } from 'next/navigation';
import { ManufacturingScreen } from '../../../../../components/manufacturing/ManufacturingScreens';
import { boms } from '../../../../../components/manufacturing/fixture';

// Static export (ADR-0022): one page per fixture record.
export const dynamicParams = false;
export const generateStaticParams = () => boms.map((r) => ({ id: r.id }));

export default async function ManufacturingBomPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!boms.some((r) => r.id === id)) notFound();
  return <ManufacturingScreen view="bom" id={id} />;
}

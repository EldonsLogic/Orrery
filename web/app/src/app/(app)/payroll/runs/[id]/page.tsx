import { notFound } from 'next/navigation';
import { PayrollScreen } from '../../../../../components/payroll/PayrollScreens';
import { runs } from '../../../../../components/payroll/fixture';

// Static export (ADR-0022): one page per fixture record.
export const dynamicParams = false;
export const generateStaticParams = () => runs.map((r) => ({ id: r.id }));

export default async function PayrollRunPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!runs.some((r) => r.id === id)) notFound();
  return <PayrollScreen view="run" id={id} />;
}

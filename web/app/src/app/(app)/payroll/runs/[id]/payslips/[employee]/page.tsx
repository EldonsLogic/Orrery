import { notFound } from 'next/navigation';
import { PayrollScreen } from '../../../../../../../components/payroll/PayrollScreens';
import { runs } from '../../../../../../../components/payroll/fixture';

export const dynamicParams = false;
export const generateStaticParams = () => runs.flatMap((r) => r.lines.map((l) => ({ id: r.id, employee: l.employeeId })));

export default async function PayslipPage({ params }: { params: Promise<{ id: string; employee: string }> }) {
  const { id, employee } = await params;
  if (!runs.some((r) => r.id === id && r.lines.some((l) => l.employeeId === employee))) notFound();
  return <PayrollScreen view="payslip" id={id} employeeId={employee} />;
}

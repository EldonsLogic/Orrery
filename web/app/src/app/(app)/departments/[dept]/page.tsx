import { notFound } from 'next/navigation';
import { DepartmentPage } from '../../../../components/departments/DepartmentPage';
import type { DepartmentId } from '../../../../departments/types';

// Static export (ADR-0022): one page per department. Data is synthetic until the live adapter exists.
const ids: ReadonlyArray<DepartmentId> = ['sales', 'purchasing', 'inventory', 'accounting'];
export const dynamicParams = false;
export const generateStaticParams = () => ids.map((dept) => ({ dept }));

export default async function Page({ params }: { params: Promise<{ dept: string }> }) {
  const { dept } = await params;
  if (!ids.includes(dept as DepartmentId)) notFound();
  return <DepartmentPage dept={dept as DepartmentId} />;
}

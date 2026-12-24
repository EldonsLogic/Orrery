import { notFound } from 'next/navigation';
import { RecordPageScreen } from '../../../../../components/records/DemoScreens';
import { fixtureData } from '../../../../../records/fixture/rows';
import styles from '../../../../../components/records/Records.module.css';

// Static export (ADR-0022): one page per Blueprint entity from the fixture. Writes wait for the gateway (PLT-009).
export const dynamicParams = false;
export const generateStaticParams = () => fixtureData.entities.filter((e) => e.kind !== 'child').map((e) => ({ entity: e.id }));

export default async function ImportPage({ params }: { params: Promise<{ entity: string }> }) {
  const { entity } = await params;
  if (!fixtureData.entities.some((e) => e.id === entity && e.kind !== 'child')) notFound();
  return (
    <div className={styles.page}>
      <RecordPageScreen entityId={entity} page="import" />
    </div>
  );
}

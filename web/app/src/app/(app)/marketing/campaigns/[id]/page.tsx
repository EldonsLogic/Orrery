import { notFound } from 'next/navigation';
import { MarketingScreen } from '../../../../../components/marketing/MarketingScreens';
import { campaigns } from '../../../../../components/marketing/fixture';

// Static export (ADR-0022): one page per fixture record.
export const dynamicParams = false;
export const generateStaticParams = () => campaigns.map((r) => ({ id: r.id }));

export default async function MarketingCampaignPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!campaigns.some((r) => r.id === id)) notFound();
  return <MarketingScreen view="campaign" id={id} />;
}

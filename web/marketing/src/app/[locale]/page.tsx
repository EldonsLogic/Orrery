import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { Home } from '../../components/Home';
import { isLocale } from '../../i18n';
import { buildMetadata } from '../../site/seo';
import { getT } from '../../site/translator';

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = getT(locale, 'home');
  return buildMetadata(locale, '', t('title'), t('tagline'));
}

export default function Page() {
  return <Home />;
}

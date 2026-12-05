import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { Home } from '../../components/home/Home';
import { isLocale } from '../../i18n';
import { homeCopy, lookup } from '../../site/home';
import { buildMetadata } from '../../site/seo';

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const copy = homeCopy(locale);
  const title = `Seshna — ${lookup(copy, 'hero.line1')} ${lookup(copy, 'hero.line2')}`;
  return buildMetadata(locale, '', title, lookup(copy, 'hero.description'));
}

export default async function Page({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  return <Home locale={locale} />;
}

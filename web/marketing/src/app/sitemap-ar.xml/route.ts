import { sitemapXml } from '../../site/seo';

export const dynamic = 'force-static';

export function GET() {
  return new Response(sitemapXml('ar'), { headers: { 'content-type': 'application/xml; charset=utf-8' } });
}

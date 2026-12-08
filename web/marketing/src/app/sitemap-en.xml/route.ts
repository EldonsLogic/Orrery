import { sitemapXml } from '../../site/seo';

export const dynamic = 'force-static';

export function GET() {
  return new Response(sitemapXml('en'), { headers: { 'content-type': 'application/xml; charset=utf-8' } });
}

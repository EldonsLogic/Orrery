import { useLocale, useTranslations } from 'next-intl';
import type { FactoryReviewPort } from '../../factory/port';
import { plainText } from '../../factory/text';
import type { ComponentRequestRecord } from '../../factory/types';

/** A name is one line of text: spaces, tabs and line breaks in it become one space, and a name of nothing else is no name. */
const oneLine = (v: unknown) => plainText(typeof v === 'string' ? v.replace(/[\p{Zs}\t\n]+/gu, ' ').trim() : v, 80);

/** What a request is called: our name for a made-up one, else the name in its draft, else what was asked for as it was stored. */
export function useRequestName(port: FactoryReviewPort) {
  const t = useTranslations('console.factory.sample');
  const locale = useLocale() === 'ar' ? 'ar' : 'en';
  return (r: ComponentRequestRecord): string => {
    const ref = r.need?.ref;
    if (port.sample && typeof ref === 'string' && t.has(ref)) return t(ref);
    return oneLine(r.draft?.manifest?.name?.[locale]) || oneLine(ref);
  };
}

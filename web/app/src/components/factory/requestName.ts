import { useLocale, useTranslations } from 'next-intl';
import type { FactoryReviewPort } from '../../factory/port';
import { plainText } from '../../factory/text';
import type { ComponentRequestRecord } from '../../factory/types';

/** What a request is called: our name for a made-up one, else the name in its draft, else what was asked for as it was stored. */
export function useRequestName(port: FactoryReviewPort) {
  const t = useTranslations('console.factory.sample');
  const locale = useLocale() === 'ar' ? 'ar' : 'en';
  return (r: ComponentRequestRecord): string => {
    const ref = r.need?.ref;
    if (port.sample && typeof ref === 'string' && t.has(ref)) return t(ref);
    return plainText(r.draft?.manifest?.name?.[locale], 80) || plainText(ref, 80);
  };
}

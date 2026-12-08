// Server-side translator: the same messages next-intl serves to client components, without a request config
// (the static export has no request). A missing key throws at build time, so a page can never ship without copy.
import { createTranslator } from 'next-intl';
import { messages, type Locale } from '../i18n';

export type T = (key: string) => string;

export function getT(locale: Locale, namespace: string): T {
  const t = createTranslator({
    locale,
    messages: messages[locale],
    namespace,
    onError: (error: Error) => {
      throw error;
    },
  } as never) as (key: never) => string;
  return (key) => t(key as never);
}

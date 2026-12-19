'use client';

// WEB-062: this tab's new orders on their own line, apart from the invoiced sales figures.
import { useEffect, useState } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { draftOrders } from '../../records/demoStore';
import { figureText, periodText } from '../../reports/format';
import { fixtureCurrency } from '../../reports/fixture';
import { Alert } from '../../ui';

export function DraftOrdersLine({ scope, period }: { scope: string; period: string }) {
  const t = useTranslations('records.demo');
  const tc = useTranslations('home.currency');
  const locale = useLocale();
  const [drafts, setDrafts] = useState<ReturnType<typeof draftOrders>>();
  // After mount: sessionStorage exists only in the browser.
  useEffect(() => setDrafts(draftOrders(scope, period)), [scope, period]);
  if (!drafts?.total) return null;
  return (
    <div data-testid="draft-orders">
      <Alert tone="info">
        {t('draftOrders', { month: periodText(period, locale), count: drafts.count, n: figureText(drafts.count, locale, 'latn'), currency: tc(fixtureCurrency), amount: figureText(drafts.value, locale, 'latn') })}
      </Alert>
    </div>
  );
}

'use client';

// WEB-062: the names of the practice company's figures, queues and states, laid over the reports or departments catalogue.
import type { ReactNode } from 'react';
import { NextIntlClientProvider, useLocale, useMessages } from 'next-intl';

type Tree = Record<string, unknown>;

export function PracticeLabels({ ns, children }: { ns: 'reports' | 'departments'; children: ReactNode }) {
  const locale = useLocale();
  const outer = useMessages() as unknown as Tree;
  const mine = outer.practiceHome as Record<'metrics' | 'entities' | 'states' | 'queues' | 'intro', Tree>;
  const { failedBody } = outer.practiceHome as { failedBody: string };
  const base = outer[ns] as Record<string, Tree>;
  const merged =
    ns === 'reports'
      ? { ...base, metrics: mine.metrics, errors: { ...base.errors, 'RPT-007': failedBody } } // one month only: no other period to choose
      : {
          ...base,
          metrics: mine.metrics,
          intro: mine.intro,
          attention: { ...base.attention, items: { ...(base.attention.items as Tree), ...mine.queues } },
          recent: {
            ...base.recent,
            entities: { ...(base.recent.entities as Tree), ...mine.entities },
            states: { ...(base.recent.states as Tree), ...mine.states },
          },
        };
  return (
    <NextIntlClientProvider locale={locale} messages={{ ...outer, [ns]: merged } as never} timeZone="UTC">
      {children}
    </NextIntlClientProvider>
  );
}

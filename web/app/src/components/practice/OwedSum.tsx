import type { ReactNode } from 'react';
import { useTranslations } from 'next-intl';
import type { Owed } from '../../home/practiceParts';

/** The sum between two figures of what customers owe: now and waiting, less the payments that wait, leaves what is owed in the end. */
export function OwedSum({ owed, amount, className }: { owed: Owed; amount: (value: string) => ReactNode; className?: string }) {
  const t = useTranslations('practiceHome');
  return <p className={className}>{t.rich('owedAfter', { sum: () => amount(owed.sum), less: () => amount(owed.less), left: () => amount(owed.left) })}</p>;
}

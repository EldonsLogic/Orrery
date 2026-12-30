import { useTranslations } from 'next-intl';

/** The people and helpers of the made-up staff records, by the ids those records use. Any other id is shown as it is. */
const MADE_UP = ['staff-fixture-1', 'staff-fixture-2', 'staff-fixture-8', 'staff-fixture-9', 'person-fixture-1', 'person-fixture-2', 'agent-discovery', 'agent-drafter'];

export function usePersonName() {
  const t = useTranslations('console.people');
  return (id: string): string => (MADE_UP.includes(id) ? t(id) : id);
}

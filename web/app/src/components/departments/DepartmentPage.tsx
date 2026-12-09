'use client';

import { useTranslations } from 'next-intl';
import { fakePort } from '../../departments/fixture';
import { fixtureData } from '../../records/fixture/rows';
import type { DepartmentId } from '../../departments/types';
import { DepartmentsMessages, DepartmentsView } from './DepartmentsView';

const port = fakePort();
const linkable = fixtureData.entities.map((e) => e.id);

// WEB-025: fixtures and a fake port only. Not wired to the live host; no nav link yet.
export function DepartmentPage({ dept }: { dept: DepartmentId }) {
  return (
    <DepartmentsMessages>
      <Inner dept={dept} />
    </DepartmentsMessages>
  );
}

function Inner({ dept }: { dept: DepartmentId }) {
  const t = useTranslations('departments');
  return <DepartmentsView port={port} department={dept} linkable={linkable} notice={t('sampleNotice')} />;
}

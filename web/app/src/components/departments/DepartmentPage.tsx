'use client';

import { useMemo } from 'react';
import { useTranslations } from 'next-intl';
import { fakePort } from '../../departments/fixture';
import { createHttpDepartmentsPort } from '../../departments/httpPort';
import { identityOf, liveDataEnabled } from '../../lib/liveData';
import type { SessionClaims } from '../../lib/session';
import { fixtureData } from '../../records/fixture/rows';
import type { DepartmentId } from '../../departments/types';
import { useSession } from '../shell/SessionProvider';
import { DepartmentsMessages, DepartmentsView } from './DepartmentsView';

const linkable = fixtureData.entities.map((e) => e.id);

// WEB-025: sample data unless the live flag is set. The view is rebuilt for every tenant, role set and session.
export function DepartmentPage({ dept }: { dept: DepartmentId }) {
  const { session } = useSession();
  if (session.status !== 'ready') return null;
  return (
    <DepartmentsMessages>
      <Inner key={identityOf(session.claims)} claims={session.claims} dept={dept} />
    </DepartmentsMessages>
  );
}

function Inner({ claims, dept }: { claims: SessionClaims; dept: DepartmentId }) {
  const t = useTranslations('departments');
  const live = liveDataEnabled();
  const port = useMemo(() => (live ? createHttpDepartmentsPort() : fakePort(claims.roles)), [live, claims]);
  return <DepartmentsView port={port} department={dept} linkable={linkable} notice={live ? undefined : t('sampleNotice')} />;
}

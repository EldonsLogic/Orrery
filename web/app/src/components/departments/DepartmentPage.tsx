'use client';

import { useMemo, useState } from 'react';
import { useTranslations } from 'next-intl';
import { createPracticeDepartmentsPort } from '../../departments/demoPort';
import { fakePort } from '../../departments/fixture';
import { createHttpDepartmentsPort } from '../../departments/httpPort';
import { practiceOn, type Figures } from '../../home/practice';
import practiceStyles from '../../home/Practice.module.css';
import { PracticeLabels } from '../../home/PracticeLabels';
import { PracticeState, usePracticeFigures } from '../../home/PracticeState';
import { onlineDemo } from '../../lib/live';
import { identityOf, liveDataEnabled, useListDenied } from '../../lib/liveData';
import type { SessionClaims } from '../../lib/session';
import { fixtureData } from '../../records/fixture/rows';
import type { DepartmentId } from '../../departments/types';
import { Alert } from '../../ui';
import { WaitingCall } from '../practice/WaitingCall';
import { useSession } from '../shell/SessionProvider';
import { DepartmentsMessages, DepartmentsView } from './DepartmentsView';
import styles from './Departments.module.css';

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
  if (practiceOn(`/departments/${dept}/`)) return <Practice dept={dept} />;
  return liveDataEnabled() ? <Live dept={dept} /> : <Sample claims={claims} dept={dept} />;
}

/** WEB-062: one department of the judge's practice company. */
function Practice({ dept }: { dept: DepartmentId }) {
  const t = useTranslations('departments');
  const { state, retry } = usePracticeFigures(true);
  if (state.kind === 'ready') {
    return (
      <PracticeLabels ns="departments">
        <PracticeHome data={state.data} dept={dept} />
      </PracticeLabels>
    );
  }
  return (
    <section className={styles.page} aria-labelledby="departments-title">
      <h1 id="departments-title" className={styles.heading}>{t(`names.${dept}`)}</h1>
      <PracticeState state={state} retry={retry} />
    </section>
  );
}

function PracticeHome({ data, dept }: { data: Figures; dept: DepartmentId }) {
  const t = useTranslations('departments');
  const tp = useTranslations('practiceHome');
  const [fresh, setFresh] = useState(data);
  const port = useMemo(() => createPracticeDepartmentsPort(data, setFresh), [data]);
  if (!data.departments.departments.includes(dept)) {
    return (
      <section className={styles.page} aria-labelledby="departments-title">
        <h1 id="departments-title" className={styles.heading}>{t(`names.${dept}`)}</h1>
        <Alert tone="info" title={tp('line')}>
          <p>{tp('absent', { name: t(`names.${dept}`) })}</p>
        </Alert>
      </section>
    );
  }
  // No links to lists: what needs attention here waits for a decision, and the line above leads to the approvals.
  return (
    <div className={dept === 'inventory' ? practiceStyles.stock : practiceStyles.departments}>
      <DepartmentsView port={port} department={dept} notice={dept === 'inventory' ? `${tp('line')} ${tp('stock')}` : <WaitingCall count={fresh.waiting} />} />
    </div>
  );
}

function Sample({ claims, dept }: { claims: SessionClaims; dept: DepartmentId }) {
  const t = useTranslations('departments');
  const port = useMemo(() => fakePort(claims.roles), [claims]);
  return <DepartmentsView port={port} department={dept} linkable={linkable} notice={onlineDemo() ? undefined : t('sampleNotice')} />;
}

function Live({ dept }: { dept: DepartmentId }) {
  const t = useTranslations('departments');
  const { port, denied } = useListDenied(createHttpDepartmentsPort);
  if (denied) {
    return (
      <section className={styles.page} aria-labelledby="departments-title">
        <h1 id="departments-title" className={styles.heading}>{t(`names.${dept}`)}</h1>
        <Alert tone="danger" title={t('errors.title')}>
          <p>{t('errors.denied')}</p>
        </Alert>
      </section>
    );
  }
  // No links: the record screens still show sample data.
  return <DepartmentsView port={port} department={dept} />;
}

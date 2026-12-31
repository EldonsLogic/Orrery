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
import { tablesOf, waitingOf } from '../../home/practiceParts';
import { onlineDemo } from '../../lib/live';
import { identityOf, liveDataEnabled, useListDenied } from '../../lib/liveData';
import type { SessionClaims } from '../../lib/session';
import { fixtureData } from '../../records/fixture/rows';
import { recordHref } from '../../records/href';
import type { DepartmentHome, DepartmentId, HomeFigure } from '../../departments/types';
import { Alert } from '../../ui';
import { BrokenPart, Beside, GoTo, MadeUp, PracticeNotice, PracticeTables } from '../practice/PracticeParts';
import { useSession } from '../shell/SessionProvider';
import { mayOpen } from '../../access/pages';
import { DepartmentsMessages, DepartmentsView } from './DepartmentsView';
import styles from './Departments.module.css';

const linkable = fixtureData.entities.map((e) => e.id);

/** WEB-062: where each department of the practice company leads: an address, or a record type of the plan. */
const GO: Record<DepartmentId, ReadonlyArray<readonly [string, string]>> = {
  sales: [['customer', 'customers'], ['sales_invoice', 'salesInvoices'], ['/reminders/', 'reminders']],
  purchasing: [['supplier', 'suppliers'], ['purchase_invoice', 'purchaseInvoices']],
  inventory: [['/reports/', 'reports']],
  accounting: [['/reports/', 'reports'], ['/reminders/', 'reminders']],
};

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
  // Stock that is not counted (an older answer) has no figures: the page then says so and claims nothing else.
  const uncounted = dept === 'inventory' && !(data.departments.homes.inventory as { figures?: unknown[] } | undefined)?.figures?.length;
  const beside = (home: DepartmentHome, f: HomeFigure) => {
    const found = waitingOf(fresh.departments.waiting, home.id);
    return (
      <>
        <MadeUp metric={f.metric_id} vat={fresh.vatRegistered} />
        {found && found !== 'broken' ? <Beside amount={found[f.metric_id]} currency={f.currency} /> : null}
      </>
    );
  };
  const after = (home: DepartmentHome) => (
    <>
      {waitingOf(fresh.departments.waiting, home.id) === 'broken' ? <BrokenPart /> : null}
      <PracticeTables found={tablesOf(fresh.departments.tables, home.id, fresh.names)} currency={fresh.currency} vat={fresh.vatRegistered} asOf={fresh.period.as_of} />
      <GoTo to={GO[home.id].map(([to, label]) => [to.startsWith('/') ? to : recordHref(to), label])} />
    </>
  );
  // No links in the queues: what needs attention here waits for a decision, and the line above leads to the approvals.
  return (
    <div className={uncounted ? practiceStyles.stock : dept === 'inventory' ? practiceStyles.counted : practiceStyles.departments}>
      <DepartmentsView
        port={port}
        department={dept}
        beside={beside}
        after={after}
        // Inventory too: a purchase order that waits is why an item is low, and its approval changes that.
        notice={uncounted ? `${tp('line')} ${tp('stock')}` : <PracticeNotice count={fresh.waiting} />}
      />
    </div>
  );
}

function Sample({ claims, dept }: { claims: SessionClaims; dept: DepartmentId }) {
  const t = useTranslations('departments');
  const { access } = useSession();
  // The sample stands in for the server: it offers and shows the departments that the table opens (access/pages.ts).
  const port = useMemo(() => {
    const opens = (id: DepartmentId) => mayOpen(access.plan, claims.roles, `/departments/${id}/`);
    const all = fakePort();
    return { ...all, list: async () => (await all.list()).filter(opens), home: async (id: DepartmentId) => (opens(id) ? all.home(id) : { ok: false as const, code: 'DEP-001' as const }) };
  }, [access.plan, claims]);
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
          <span hidden data-page-state="error" />
          <p>{t('errors.denied')}</p>
        </Alert>
      </section>
    );
  }
  // No links: the record screens still show sample data.
  return <DepartmentsView port={port} department={dept} />;
}

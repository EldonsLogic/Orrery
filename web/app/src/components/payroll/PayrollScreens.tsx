'use client';

// Host side of the payroll screens: the table of pages says who opens one (access/pages.ts).
import { useTranslations } from 'next-intl';
import { callerOf } from '../../lib/session';
import { useOpens, useSession } from '../shell/SessionProvider';
import { Spinner } from '../../ui';
import { accessFor } from './access';
import { runs } from './fixture';
import { EgyptForms, ExportIndex, QatarWps, SaudiMudad, UaeWps } from './ExportViews';
import { Payslip } from './Payslip';
import { RunList, RunRecord } from './PayrollViews';

export type PayrollScreenProps =
  | { view: 'runs' | 'exports' | 'qatarWps' | 'egyptForms' | 'saudiMudad' | 'uaeWps' }
  | { view: 'run'; id: string }
  | { view: 'payslip'; id: string; employeeId: string };

export function PayrollScreen(props: PayrollScreenProps) {
  const { session } = useSession();
  const opens = useOpens();
  const t = useTranslations('payroll');
  if (session.status !== 'ready') return <Spinner label={t('loading')} />;
  const access = accessFor(opens, callerOf(session.claims).roleIds);
  switch (props.view) {
    case 'runs':
      return <RunList access={access} rows={runs} />;
    case 'run': {
      // Keyed by workspace, person, roles, session and run so a local decision never carries to another run or caller.
      const { tenantId, personId, roles, sessionVersion } = session.claims;
      return <RunRecord key={JSON.stringify([tenantId, personId, roles, sessionVersion, props.id])} access={access} id={props.id} />;
    }
    case 'payslip':
      return <Payslip access={access} runId={props.id} employeeId={props.employeeId} />;
    case 'exports':
      return <ExportIndex access={access} />;
    case 'qatarWps':
      return <QatarWps access={access} rows={runs} />;
    case 'egyptForms':
      return <EgyptForms access={access} rows={runs} />;
    case 'saudiMudad':
      return <SaudiMudad access={access} rows={runs} />;
    case 'uaeWps':
      return <UaeWps access={access} rows={runs} />;
  }
}

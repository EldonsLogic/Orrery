'use client';

import Link from 'next/link';
import { Component, useEffect, useState, type ReactNode } from 'react';
import { useTranslations } from 'next-intl';
import { Alert } from '../ui';
import { OwnerApprovalView } from '../components/approval/OwnerApprovalView';
import styles from '../components/approval/Approval.module.css';
import type { LiveServices } from '../lib/live';
import { fetchReview, type LiveReview } from './live';
import type { ApprovalPort } from './types';

/** There is no way to record a decision in the demo; the buttons are disabled and this port refuses as well. */
const noPort: ApprovalPort = { decide: async () => ({ ok: false, code: 'generic' }) };

/** A review the screen cannot draw shows the error instead. */
class Drawn extends Component<{ fallback: ReactNode; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError = () => ({ failed: true });
  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

/** The owner review of the interview's draft (WEB-062). Read-only until the owner sign-in exists (Q-897). */
export function LiveApproval({ services }: { services: LiveServices }) {
  const t = useTranslations('ownerApproval');
  const [state, setState] = useState<LiveReview>({ status: 'loading' });
  const { url, token } = services;
  useEffect(() => {
    const abort = new AbortController();
    void fetchReview({ url, token }, abort.signal).then((s) => {
      if (!abort.signal.aborted) setState(s);
    });
    return () => abort.abort();
  }, [url, token]);

  const failed = <Alert tone="danger" title={t('title')}>{t('live.error')}</Alert>;
  if (state.status === 'review') {
    return (
      <Drawn fallback={failed}>
        <div className={styles.route}>
          <Alert tone="info" title={t('live.readOnlyTitle')}>{t('live.readOnly')}</Alert>
          <OwnerApprovalView view={state.view} port={noPort} />
        </div>
      </Drawn>
    );
  }
  if (state.status === 'error') return failed;
  return (
    <Alert tone="info" title={t('title')}>
      {t(`live.${state.status}`)} {state.status === 'incomplete' ? <Link href="/chat/">{t('live.toChat')}</Link> : null}
    </Alert>
  );
}

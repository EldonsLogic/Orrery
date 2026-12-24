'use client';

import Link from 'next/link';
import { Component, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useTranslations } from 'next-intl';
import { Alert, TextField } from '../ui';
import { OwnerApprovalView } from '../components/approval/OwnerApprovalView';
import { NotCovered } from '../components/origins/NotCovered';
import { PlanOrigins } from '../components/origins/PlanOrigins';
import styles from '../components/approval/Approval.module.css';
import type { LiveServices } from '../lib/live';
import { messagePath } from './labels';
import { fetchReview, livePort, type LiveReview } from './live';
import type { ApprovalPort, ReviewModel } from './types';

/** A review the screen cannot draw shows the error instead. */
class Drawn extends Component<{ fallback: ReactNode; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError = () => ({ failed: true });
  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

const goLiveBlocked = (v: ReviewModel) => {
  const gaps = v.sections.find((s) => s.id === 'gaps');
  return gaps && gaps.id === 'gaps' && typeof gaps.blocksProductionKey === 'string' ? gaps.blocksProductionKey : null;
};

/** The owner review of the interview's draft (WEB-062), with decisions behind a fresh code from the owner's app. */
export function LiveApproval({ services }: { services: LiveServices }) {
  const t = useTranslations('ownerApproval');
  const [state, setState] = useState<LiveReview>({ status: 'loading' });
  const [code, setCode] = useState('');
  const codeRef = useRef('');
  const { url, token } = services;
  const load = useCallback((signal?: AbortSignal) => {
    void fetchReview({ url, token }, signal).then((s) => {
      if (!signal?.aborted) setState(s);
    });
  }, [url, token]);
  useEffect(() => {
    const abort = new AbortController();
    load(abort.signal);
    return () => abort.abort();
  }, [load]);
  const port = useMemo<ApprovalPort>(() => {
    const inner = livePort({ url, token }, () => codeRef.current);
    return {
      decide: async (req) => {
        const res = await inner.decide(req);
        codeRef.current = '';  // a code is good for one decision only
        setCode('');
        if (res.ok) load();
        return res;
      },
    };
  }, [url, token, load]);

  const failed = <Alert tone="danger" title={t('title')}>{t('live.error')}</Alert>;
  if (state.status === 'review') {
    const blocked = goLiveBlocked(state.view);
    const say = (key: string) => (t.has(messagePath(key)) ? t(messagePath(key)) : t('ui.unknownLabel'));
    return (
      <Drawn fallback={failed}>
        <div className={styles.route}>
          <Alert tone="info" role="status" title={t('live.examples')} />
          {blocked ? <Alert tone="warning" role="status" title={say(blocked)} /> : null}
          {state.view.canDecide ? (
            <TextField
              id="oa-step-up-code"
              label={t('live.code')}
              hint={t('live.codeHint')}
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={8}
              dir="ltr"
              value={code}
              onChange={(e) => {
                codeRef.current = e.target.value;
                setCode(e.target.value);
              }}
            />
          ) : null}
          <OwnerApprovalView view={state.view} port={port} origins={<><NotCovered data={state.notCovered} /><PlanOrigins origins={state.origins} deciding /></>} />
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

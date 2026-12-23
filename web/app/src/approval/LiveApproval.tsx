'use client';

import Link from 'next/link';
import { Component, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useTranslations } from 'next-intl';
import { Alert, TextField } from '../ui';
import { OwnerApprovalView } from '../components/approval/OwnerApprovalView';
import { PlanOrigins } from '../components/origins/PlanOrigins';
import styles from '../components/approval/Approval.module.css';
import { TestPhone } from '../demo/TestPhone';
import type { LiveServices } from '../lib/live';
import { messagePath } from './labels';
import { TryPlan } from './TryPlan';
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
  const { url, token, online } = services;
  const td = useTranslations('demo');
  const [decided, setDecided] = useState(0); // the test phone shows its next code after each decision
  const load = useCallback((signal?: AbortSignal) => {
    void fetchReview({ url, token, online }, signal).then((s) => {
      if (!signal?.aborted) setState(s);
    });
  }, [url, token, online]);
  useEffect(() => {
    const abort = new AbortController();
    load(abort.signal);
    return () => abort.abort();
  }, [load]);
  const port = useMemo<ApprovalPort>(() => {
    const inner = livePort({ url, token, online }, () => codeRef.current);
    return {
      decide: async (req) => {
        const res = await inner.decide(req);
        codeRef.current = '';  // a code is good for one decision only
        setCode('');
        setDecided((n) => n + 1);
        if (res.ok) load();
        return res;
      },
    };
  }, [url, token, online, load]);

  const failed = <Alert tone="danger" title={t('title')}>{online ? td('error') : t('live.error')}</Alert>;
  if (state.status === 'review') {
    const blocked = goLiveBlocked(state.view);
    const say = (key: string) => (t.has(messagePath(key)) ? t(messagePath(key)) : t('ui.unknownLabel'));
    const stepUp = (
      <>
        {online ? <TestPhone decided={decided} /> : null}
        <TextField
          id="oa-step-up-code"
          label={online ? td('phone.field') : t('live.code')}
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
      </>
    );
    return (
      <Drawn fallback={failed}>
        <div className={styles.route}>
          <Alert tone="info" role="status" title={t('live.examples')} />
          {blocked ? <Alert tone="warning" role="status" title={say(blocked)} /> : null}
          <OwnerApprovalView view={state.view} port={port} origins={<PlanOrigins origins={state.origins} deciding />} stepUp={stepUp} approved={<TryPlan services={services} />} />
        </div>
      </Drawn>
    );
  }
  if (state.status === 'error') return failed;
  return (
    <Alert tone="info" title={t('title')}>
      {online && state.status === 'expired' ? td('error') : t(`live.${state.status}`)} {state.status === 'incomplete' ? <Link href="/chat/">{t('live.toChat')}</Link> : null}
    </Alert>
  );
}

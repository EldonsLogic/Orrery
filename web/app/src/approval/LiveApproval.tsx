'use client';

import Link from 'next/link';
import { Component, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useTranslations } from 'next-intl';
import { Alert, Button, TextField } from '../ui';
import { OwnerApprovalView } from '../components/approval/OwnerApprovalView';
import styles from '../components/approval/Approval.module.css';
import { NotCovered } from '../components/origins/NotCovered';
import { TestPhone } from '../demo/TestPhone';
import { WayOn } from '../demo/WayOn';
import type { LiveServices } from '../lib/live';
import { TryPlan } from './TryPlan';
import { formKey } from './decide';
import { fetchReview, livePort, type LiveReview } from './live';
import type { ApprovalPort } from './types';

/** Refusals about the code, the session or a changed plan: reading the plan's state again would add nothing. */
const SAYS_IT_ALL = ['code_missing', 'step_up_failed', 'step_up_locked', 'session_expired', 'OA-006'];

/** A review the screen cannot draw shows the error instead. */
class Drawn extends Component<{ fallback: ReactNode; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError = () => ({ failed: true });
  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

/** The owner review of the interview's draft (WEB-062), with decisions behind a fresh code from the owner's app. */
export function LiveApproval({ services }: { services: LiveServices }) {
  const t = useTranslations('ownerApproval');
  const [state, setState] = useState<LiveReview>({ status: 'loading' });
  const [code, setCode] = useState('');
  const codeRef = useRef('');
  const { url, token, online } = services;
  const td = useTranslations('demo');
  const [decided, setDecided] = useState(0); // the test phone shows its next code after each decision
  const asked = useRef(0); // how often the plan was asked for: a slow answer never replaces what was asked for after it
  const load = useCallback((signal?: AbortSignal) => {
    asked.current += 1; // nothing can be asked while this one is under way, so its own answer is always the newest
    void fetchReview({ url, token, online }, signal).then((s) => {
      if (!signal?.aborted) setState(s);
    });
  }, [url, token, online]);
  // After a refusal: another tab or owner may have decided meanwhile. Only the same plan's newer state replaces what is on
  // the screen; anything else keeps the page and the reason (a changed plan is OA-006, which asks to read it again).
  const refresh = useCallback(() => {
    const mine = ++asked.current;
    void fetchReview({ url, token, online }).then((s) => {
      if (s.status === 'review' && mine === asked.current) setState((old) => (old.status === 'review' && formKey(old.view) === formKey(s.view) ? s : old));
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
        else if (!SAYS_IT_ALL.includes(res.code)) refresh();
        return res;
      },
    };
  }, [url, token, online, load, refresh]);

  // Before there is a plan to decide on, the page still has its heading.
  const titled = (notice: ReactNode) => (
    <div className={styles.route}>
      <h1 className={styles.title}>{t('title')}</h1>
      {notice}
    </div>
  );
  const again = () => {
    setState({ status: 'loading' });
    load();
  };
  const failed = titled(
    <Alert tone="danger">
      <span hidden data-page-state="error" />
      {online ? td('error') : t('live.error')} {online ? <Button variant="secondary" size="sm" onClick={again}>{td('retry')}</Button> : null}
    </Alert>,
  );
  if (state.status === 'review') {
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
        <OwnerApprovalView
          view={state.view}
          port={port}
          origins={state.origins}
          beforePlan={state.notCovered === null ? null : <NotCovered data={state.notCovered} />}
          coverageNote={t('live.examples')}
          draftNote={online ? td('draft') : undefined}
          stepUp={stepUp}
          approved={<>{online ? <WayOn /> : null}<TryPlan services={services} /></>}
        />
      </Drawn>
    );
  }
  if (state.status === 'error') return failed;
  return titled(
    <Alert tone="info">
      {state.status === 'loading' ? <span hidden data-page-state="loading" /> : state.status === 'expired' ? <span hidden data-page-state="error" /> : null}
      {online && state.status === 'expired' ? td('error') : t(`live.${state.status}`)} {state.status === 'incomplete' ? <Link href="/chat/">{t('live.toChat')}</Link> : null}
    </Alert>,
  );
}

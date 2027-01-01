'use client';

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { mayOpen } from '../../access/pages';
import { readAnswer, type PlanAnswer } from '../../access/plan';
import { sampleAnswer } from '../../access/sample';
import {
  fixtureSession,
  placeholderSignOut,
  placeholderSwitchWorkspace,
  type SessionClaims,
  type SessionState,
  type SignOutHandler,
  type SwitchWorkspaceHandler,
} from '../../lib/session';

/** `plan` is null while it is read and after a failed or unreadable answer: then only the start page opens (WEB-011). */
export type PlanState = PlanAnswer | { status: 'loading'; plan: null };
/** Where the company's applied plan comes from. `now`: it is here already (the sample). `read`: ask for it, for the caller's own company. */
export type PlanPort = { now: (claims: SessionClaims) => unknown } | { read: (claims: SessionClaims, signal: AbortSignal) => Promise<unknown> };
const samplePort: PlanPort = { now: sampleAnswer };
const LOADING: PlanState = { status: 'loading', plan: null };

type SessionApi = {
  session: SessionState;
  access: PlanState;
  retryPlan: () => void;
  /** True while a token for another tenant is being fetched. */
  switching: boolean;
  /** True after a switch was refused; cleared by the next attempt or `dismissError`. */
  switchFailed: boolean;
  switchWorkspace: (tenantId: string) => Promise<void>;
  dismissError: () => void;
  signOut: () => Promise<void>;
  /** Re-reads the session; the placeholder just returns to the fixture. */
  retry: () => void;
};

const SessionContext = createContext<SessionApi | null>(null);

export function useSession(): SessionApi {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error('useSession outside SessionProvider');
  return ctx;
}

type Opens = (address: string) => boolean;
/** The one table (access/pages.ts), asked for the person signed in. Every screen that decides whether it is open asks here (WEB-011). */
export const useOpens = (): Opens => {
  const { session, access } = useSession();
  return (address) => session.status === 'ready' && mayOpen(access.plan, session.claims.roles, address);
};

export type SessionProviderProps = {
  children: ReactNode;
  /** Tests and the real wiring pass these; the defaults are the synthetic placeholders. */
  initial?: SessionState;
  onSwitch?: SwitchWorkspaceHandler;
  onSignOut?: SignOutHandler;
  planPort?: PlanPort;
};

/** The applied plan for these claims. A new person, company, role set or session drops the old plan in the same moment, and a late answer to an older question is not used. */
function usePlan(claims: SessionClaims | null, port: PlanPort): { access: PlanState; retryPlan: () => void } {
  const [attempt, setAttempt] = useState(0);
  const [answer, setAnswer] = useState<{ to: object; access: PlanState }>();
  const question = useMemo(() => ({ claims, port, attempt }), [claims, port, attempt]);
  const here = useMemo(() => (claims && 'now' in port ? readAnswer(port.now(claims)) : undefined), [claims, port]);
  useEffect(() => {
    if (!question.claims || !('read' in question.port)) return;
    const left = new AbortController();
    const say = (access: PlanState) => !left.signal.aborted && setAnswer({ to: question, access });
    question.port.read(question.claims, left.signal).then((raw) => say(readAnswer(raw)), () => say({ status: 'failed', plan: null }));
    return () => left.abort();
  }, [question]);
  const retryPlan = useCallback(() => setAttempt((n) => n + 1), []);
  return { access: here ?? (answer?.to === question ? answer.access : LOADING), retryPlan };
}

/**
 * PLACEHOLDER session source. REAL AUTH WIRING GOES HERE: read the tenant token from the identity
 * client, expose its claims as SessionState, and exchange tokens on workspace switch; `planPort` reads the company's applied
 * plan, which decides with the claims what opens (access/pages.ts). The state
 * lives in memory only; nothing is written to storage or cookies (only the theme and language
 * preferences are, by their own hooks).
 */
export function SessionProvider({
  children,
  initial = fixtureSession,
  onSwitch = placeholderSwitchWorkspace,
  onSignOut = placeholderSignOut,
  planPort = samplePort,
}: SessionProviderProps) {
  const [session, setSession] = useState<SessionState>(initial);
  const [switching, setSwitching] = useState(false);
  const [switchFailed, setSwitchFailed] = useState(false);

  const switchWorkspace = useCallback(
    async (tenantId: string) => {
      if (session.status !== 'ready' || tenantId === session.claims.tenantId) return;
      setSwitching(true);
      setSwitchFailed(false);
      try {
        const r = await onSwitch(session.claims, tenantId);
        if (r.ok) setSession({ ...session, claims: r.claims });
        else setSwitchFailed(true); // fail closed: keep the current workspace
      } catch {
        setSwitchFailed(true);
      } finally {
        setSwitching(false);
      }
    },
    [session, onSwitch],
  );

  const signOut = useCallback(async () => {
    try {
      await onSignOut();
    } finally {
      setSession({ status: 'signedOut' });
    }
  }, [onSignOut]);

  const { access, retryPlan } = usePlan(session.status === 'ready' ? session.claims : null, planPort);

  const value = useMemo<SessionApi>(
    () => ({
      session,
      access,
      retryPlan,
      switching,
      switchFailed,
      switchWorkspace,
      dismissError: () => setSwitchFailed(false),
      signOut,
      retry: () => setSession(initial),
    }),
    [session, access, retryPlan, switching, switchFailed, switchWorkspace, signOut, initial],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

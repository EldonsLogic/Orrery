// WEB-062: the owner review read from the loopback demo host, and the owner's decisions sent back to it (ADR-0133).
// The host decides what is allowed and repeats every check; anything unexpected is an error, never fixture data.
import { parseNotCovered } from '../blueprint/notCovered';
import { parseOrigins, type Origins } from '../blueprint/origins';
import { patientFetch } from '../demo/patient';
import { access, type LiveServices } from '../lib/live';
import type { ApprovalPort, DecisionResult, ReviewModel } from './types';

export type LiveReview = { status: 'loading' | 'incomplete' | 'expired' | 'error' } | { status: 'review'; view: ReviewModel; origins: Origins | null; notCovered: ReturnType<typeof parseNotCovered> };

const SECTIONS = ['summary', 'cost', 'gaps', 'simulation'];
const LISTS = ['sections', 'confirmations', 'decisions', 'blockers', 'history'] as const;

/** The top-level parts the screen walks; anything deeper that is malformed is caught when it is drawn. */
const reviewShape = (v: unknown): v is ReviewModel => {
  if (typeof v !== 'object' || v === null) return false;
  const o = v as Record<string, unknown>;
  return LISTS.every((k) => Array.isArray(o[k])) && (o.samples === undefined || Array.isArray(o.samples)) && (o.sections as { id?: unknown }[]).every((s) => SECTIONS.includes(s?.id as string));
};

export async function fetchReview(live: LiveServices, signal?: AbortSignal): Promise<LiveReview> {
  try {
    const res = await patientFetch(`${live.url}/v1/discovery/review`, {
      ...(await access(live)),
      signal,
      cache: 'no-store',
      redirect: 'error',
    });
    const body = (await res.json().catch(() => null)) as { status?: unknown; view?: unknown; error?: { code?: unknown } } | null;
    // the host's owner session ended (a long pause): only restarting the host helps
    if (res.status === 401 && body?.error?.code === 'session_expired') return { status: 'expired' };
    if (!res.ok) return { status: 'error' };
    if (body?.status === 'incomplete') return { status: 'incomplete' };
    if (body?.status !== 'review' || !reviewShape(body.view)) return { status: 'error' };
    return { status: 'review', view: body.view, origins: parseOrigins(body), notCovered: parseNotCovered(body) };
  } catch {
    return { status: 'error' };
  }
}

const CODE = /^[0-9]{6,8}$/;

/** The words of a refusal, taken only when both languages are there. */
const words = (v: unknown): { en: string; ar: string } | undefined => {
  const o = v as { en?: unknown; ar?: unknown } | null | undefined;
  return typeof o?.en === 'string' && typeof o.ar === 'string' && o.en && o.ar ? { en: o.en, ar: o.ar } : undefined;
};
const ERROR = /^(OA-[0-9]{3}|busy|plan_not_ready|no_effect|step_up_failed|step_up_locked|session_expired)$/;

/**
 * The port for the live screen. `code()` is the one-time code the owner typed from their authenticator app: it goes in
 * the request body once, never in a URL, and a request without a well-formed code is not sent.
 */
export function livePort(live: LiveServices, code: () => string): ApprovalPort {
  return {
    decide: async (req): Promise<DecisionResult> => {
      const otp = code().trim();
      if (!CODE.test(otp)) return { ok: false, code: 'code_missing' };
      try {
        const { headers, credentials } = await access(live);
        const res = await patientFetch(`${live.url}/v1/discovery/decision`, {
          method: 'POST',
          headers: { ...headers, 'content-type': 'application/json' },
          body: JSON.stringify({ ...req, code: otp }),
          cache: 'no-store',
          credentials,
          redirect: 'error',
        });
        const body = (await res.json().catch(() => null)) as { ok?: unknown; error?: { code?: unknown; message?: unknown; question?: unknown } } | null;
        if (res.ok && body?.ok === true) return { ok: true };
        const c = body?.error?.code;
        if (typeof c !== 'string' || !ERROR.test(c)) return { ok: false, code: 'generic' };
        const message = words(body?.error?.message);
        const question = body?.error?.question;
        return { ok: false, code: c, ...(message ? { message } : {}), ...(typeof question === 'string' && question ? { question } : {}) };
      } catch {
        return { ok: false, code: 'generic' };
      }
    },
  };
}

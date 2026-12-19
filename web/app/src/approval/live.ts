// WEB-062: the owner review read from the loopback demo host. Read-only: every decision is turned off here as well as
// by the host, and anything unexpected is an error, never fixture data.
import { demoToken, type LiveServices } from '../lib/live';
import type { ReviewModel } from './types';

export type LiveReview = { status: 'loading' | 'incomplete' | 'error' } | { status: 'review'; view: ReviewModel };

const SECTIONS = ['summary', 'cost', 'gaps', 'simulation'];
const LISTS = ['sections', 'confirmations', 'decisions', 'blockers', 'history'] as const;

/** The top-level parts the screen walks; anything deeper that is malformed is caught when it is drawn. */
const reviewShape = (v: unknown): v is ReviewModel => {
  if (typeof v !== 'object' || v === null) return false;
  const o = v as Record<string, unknown>;
  return LISTS.every((k) => Array.isArray(o[k])) && (o.sections as { id?: unknown }[]).every((s) => SECTIONS.includes(s?.id as string));
};

export async function fetchReview(live: LiveServices, signal?: AbortSignal): Promise<LiveReview> {
  try {
    const res = await fetch(`${live.url}/v1/discovery/review`, {
      headers: { authorization: `Bearer ${await demoToken(live)}` },
      signal,
      cache: 'no-store',
      credentials: 'omit',
      redirect: 'error',
    });
    const body = res.ok ? ((await res.json()) as { status?: unknown; view?: unknown }) : null;
    if (body?.status === 'incomplete') return { status: 'incomplete' };
    if (body?.status !== 'review' || !reviewShape(body.view)) return { status: 'error' };
    const view = body.view;
    return { status: 'review', view: { ...view, canDecide: false, decisions: view.decisions.map((d) => ({ ...d, allowed: false })) } };
  } catch {
    return { status: 'error' };
  }
}

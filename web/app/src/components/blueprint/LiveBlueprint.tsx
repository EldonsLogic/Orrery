'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { useTranslations } from 'next-intl';
import { Alert } from '../../ui';
import { buildBlueprintView } from '../../blueprint/summary';
import type { Blueprint } from '../../blueprint/types';
import { demoToken, type LiveServices } from '../../lib/live';
import { parseOrigins, type Origins } from '../../blueprint/origins';
import { parseNotCovered } from '../../blueprint/notCovered';
import { NotCovered } from '../origins/NotCovered';
import { PlanOrigins } from '../origins/PlanOrigins';
import { BlueprintDocument } from './BlueprintView';

type State = { status: 'loading' | 'incomplete' | 'error' } | { status: 'draft'; blueprint: Blueprint; origins: Origins | null; notCovered: ReturnType<typeof parseNotCovered> };

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);
/** A minimal check of the top-level parts the viewer reads; a draft without them is shown as an error, never drawn. */
const draftShape = (b: unknown): b is Blueprint =>
  isObject(b) && isObject(b.meta) && isObject(b.compliance) && isObject(b.company) && isObject(b.company.locale);

export async function fetchDraft(live: LiveServices, signal?: AbortSignal): Promise<State> {
  try {
    const res = await fetch(`${live.url}/v1/discovery/draft`, {
      headers: { authorization: `Bearer ${await demoToken(live)}` },
      signal,
      cache: 'no-store',
      credentials: 'omit',
      redirect: 'error',
    });
    const body = res.ok ? ((await res.json()) as { status?: unknown; blueprint?: unknown }) : null;
    if (body?.status === 'incomplete') return { status: 'incomplete' };
    if (body?.status === 'draft' && draftShape(body.blueprint)) {
      return { status: 'draft', blueprint: body.blueprint, origins: parseOrigins(body), notCovered: parseNotCovered(body) };
    }
    return { status: 'error' };
  } catch {
    return { status: 'error' };
  }
}

/** The draft the interview produced (WEB-062). Read-only: no price, gaps or decision until those services are connected. */
export function LiveBlueprint({ services, roles, locale }: { services: LiveServices; roles: ReadonlyArray<string>; locale: string }) {
  const t = useTranslations('blueprint');
  const [state, setState] = useState<State>({ status: 'loading' });
  const { url, token } = services;
  useEffect(() => {
    const abort = new AbortController();
    void fetchDraft({ url, token }, abort.signal).then((s) => {
      if (!abort.signal.aborted) setState(s);
    });
    return () => abort.abort();
  }, [url, token]);

  if (state.status === 'draft') {
    try {
      return (
        <BlueprintDocument
          view={buildBlueprintView(state.blueprint, { roleIds: roles }, locale)}
          origins={<><NotCovered data={state.notCovered} /><PlanOrigins origins={state.origins} /></>}
          locale={locale}
        />
      );
    } catch {
      return <Alert tone="danger" title={t('title')}>{t('live.error')}</Alert>; // a malformed draft is not shown
    }
  }
  return (
    <Alert tone={state.status === 'error' ? 'danger' : 'info'} title={t('title')}>
      {t(`live.${state.status}`)} {state.status === 'incomplete' ? <Link href="/chat/">{t('live.toChat')}</Link> : null}
    </Alert>
  );
}

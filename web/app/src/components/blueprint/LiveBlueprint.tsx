'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { useTranslations } from 'next-intl';
import { Alert } from '../../ui';
import { buildBlueprintView } from '../../blueprint/summary';
import type { Blueprint } from '../../blueprint/types';
import { demoToken, type LiveServices } from '../../lib/live';
import { BlueprintDocument } from './BlueprintView';

type State = { status: 'loading' | 'incomplete' | 'error' } | { status: 'draft'; blueprint: Blueprint };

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
    if (body?.status === 'draft' && typeof body.blueprint === 'object' && body.blueprint) return { status: 'draft', blueprint: body.blueprint as Blueprint };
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
      return <BlueprintDocument view={buildBlueprintView(state.blueprint, { roleIds: roles }, locale)} locale={locale} />;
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

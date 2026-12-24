'use client';

import Link from 'next/link';
import { useEffect, useState, type ReactNode } from 'react';
import { useTranslations } from 'next-intl';
import { Alert } from '../../ui';
import { cx } from '../../ui/cx';
import button from '../../ui/Button.module.css';
import { demoNext } from '../../demo/api';
import { buildBlueprintView } from '../../blueprint/summary';
import type { Blueprint } from '../../blueprint/types';
import { access, type LiveServices } from '../../lib/live';
import { parseOrigins, type Origins } from '../../blueprint/origins';
import { PlanOrigins } from '../origins/PlanOrigins';
import { BlueprintDocument } from './BlueprintView';
import styles from './Blueprint.module.css';

type State = { status: 'loading' | 'incomplete' | 'error' } | { status: 'draft'; blueprint: Blueprint; origins: Origins | null };

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);
/** A minimal check of the top-level parts the viewer reads; a draft without them is shown as an error, never drawn. */
const draftShape = (b: unknown): b is Blueprint =>
  isObject(b) && isObject(b.meta) && isObject(b.compliance) && isObject(b.company) && isObject(b.company.locale);

export async function fetchDraft(live: LiveServices, signal?: AbortSignal): Promise<State> {
  try {
    const res = await fetch(`${live.url}/v1/discovery/draft`, {
      ...(await access(live)),
      signal,
      cache: 'no-store',
      redirect: 'error',
    });
    const body = res.ok ? ((await res.json()) as { status?: unknown; blueprint?: unknown; buildState?: unknown }) : null;
    if (body?.status === 'incomplete') return { status: 'incomplete' };
    if (body?.status === 'draft' && draftShape(body.blueprint)) {
      // The host says when the owner approved this very plan; the plan it sends stays the one that was read.
      const blueprint = body.buildState === 'owner_approved' ? { ...body.blueprint, meta: { ...body.blueprint.meta, buildState: body.buildState } } : body.blueprint;
      return { status: 'draft', blueprint, origins: parseOrigins(body) };
    }
    return { status: 'error' };
  } catch {
    return { status: 'error' };
  }
}

/** The draft the interview produced (WEB-062). Read-only: no price, gaps or decision until those services are connected. */
export function LiveBlueprint({ services, roles, locale }: { services: LiveServices; roles: ReadonlyArray<string>; locale: string }) {
  const t = useTranslations('blueprint');
  const td = useTranslations('demo');
  const [state, setState] = useState<State>({ status: 'loading' });
  // The online demo only: the plan page ends on the way on, the decision while there is one to make, then the practice company.
  const [on, setOn] = useState<'approval' | 'practice'>();
  const { url, token, online } = services;
  useEffect(() => {
    const abort = new AbortController();
    void fetchDraft({ url, token, online }, abort.signal).then((s) => {
      if (!abort.signal.aborted) setState(s);
    });
    if (online) {
      void demoNext(abort.signal).then((steps) => {
        if (!abort.signal.aborted) setOn((['approval', 'practice'] as const).find((s) => steps.includes(s)));
      });
    }
    return () => abort.abort();
  }, [url, token, online]);

  // Before there is a plan to draw, the page still has its heading.
  const titled = (notice: ReactNode) => (
    <div className={styles.page}>
      <h1 className={styles.title}>{t('title')}</h1>
      {notice}
    </div>
  );
  const failed = titled(<Alert tone="danger">{online ? td('error') : t('live.error')}</Alert>);
  if (state.status === 'draft') {
    try {
      return (
        <BlueprintDocument
          view={buildBlueprintView(state.blueprint, { roleIds: roles }, locale)}
          origins={<PlanOrigins origins={state.origins} />}
          locale={locale}
          fromAnswers
          after={
            on ? (
              <div>
                <Link href={`/${on}/`} className={cx(button.root, button.primary, button.md)}>
                  {td(`chat.next.${on}`)}
                </Link>
              </div>
            ) : null
          }
        />
      );
    } catch {
      return failed; // a malformed draft is not shown
    }
  }
  if (state.status === 'error') return failed;
  return titled(
    <Alert tone="info">
      {t(`live.${state.status}`)} {state.status === 'incomplete' ? <Link href="/chat/">{t('live.toChat')}</Link> : null}
    </Alert>,
  );
}

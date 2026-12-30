'use client';

import { useState } from 'react';
import { Alert } from '../../ui/Alert';
import { BoardView } from './BoardView';
import { CalendarView } from './CalendarView';
import { TimelineView } from './TimelineView';
import type { ProjectView, ProjectsData } from './fixture';
import { pick, type Locale, type Translate } from './logic';
import styles from './Projects.module.css';

const KINDS = { board: BoardView, timeline: TimelineView, calendar: CalendarView };

export type ProjectsScreenProps = {
  t: Translate;
  locale: Locale;
  data: ProjectsData;
  /** The views the host's permission check allows. The screen never decides access itself. */
  views: readonly ProjectView[];
};

/** Projects and boards (WEB-032) on fixtures: board, timeline and calendar over the same tasks. */
export function ProjectsScreen({ t, locale, data, views }: ProjectsScreenProps) {
  const [chosen, setChosen] = useState<string | null>(null);
  const known = views.filter((v) => v.kind in KINDS);
  const view = known.find((v) => v.id === chosen) ?? known[0];
  if (!view) {
    return (
      <div className={styles.page}>
        <header className={styles.header}>
          <h1 className={styles.heading}>{t('title')}</h1>
        </header>
        {/* No view allowed is a permission matter; an allowed view of a kind not drawn here is not. */}
        <Alert tone="warning"><span hidden data-page-state="error" />{t(views.length ? 'noViews' : 'denied')}</Alert>
      </div>
    );
  }
  const Body = KINDS[view.kind as keyof typeof KINDS];

  return (
    <div className={styles.page}>
      <header className={styles.header}>
        <h1 className={styles.heading}>{t('title')}</h1>
        <p className={styles.muted}>{t('sampleNotice')}</p>
      </header>
      <div className={styles.views} role="group" aria-label={t('viewsLabel')}>
        {known.map((v) => (
          <button key={v.id} type="button" className={styles.view} aria-pressed={v.id === view.id} onClick={() => setChosen(v.id)}>
            <bdi>{pick(v.labels, locale)}</bdi>
          </button>
        ))}
      </div>
      {data.tasks.length ? <Body key={view.id} t={t} locale={locale} data={data} view={view} /> : <p>{t('empty')}</p>}
    </div>
  );
}

import { Badge } from '../../ui/Badge';
import { VisuallyHidden } from '../../ui/VisuallyHidden';
import type { ProjectView, ProjectsData, Task } from './fixture';
import { boardColumns, dateOf, formatDate, pick, type Locale, type Translate } from './logic';
import styles from './Projects.module.css';

export type ViewProps = { t: Translate; locale: Locale; data: ProjectsData; view: ProjectView };

/** Columns from the Blueprint view, one swimlane per project when it asks for them. Read-only: moving a card is an engine write. */
export function BoardView({ t, locale, data, view }: ViewProps) {
  const columns = view.board?.columns ?? [];
  const lanes =
    view.board?.swimlanes === 'project'
      ? data.projects.map((p) => ({ id: p.id, name: pick(p.name, locale), tasks: data.tasks.filter((x) => x.project === p.id) }))
      : [{ id: 'all', name: '', tasks: data.tasks }];
  if (view.board?.swimlanes === 'project') {
    // The task's project is optional: such a task must not vanish from the board.
    const loose = data.tasks.filter((x) => !data.projects.some((p) => p.id === x.project));
    if (loose.length) lanes.push({ id: 'none', name: t('board.noProject'), tasks: loose });
  }

  const card = (task: Task) => {
    const status = data.taskStatuses.find((s) => s.id === task.status);
    const due = dateOf(task, 'end_date');
    return (
      <li key={task.id} className={styles.card}>
        <span className={styles.cardTitle}><bdi>{pick(task.subject, locale)}</bdi></span>
        <span className={styles.meta}>
          {status ? <Badge><bdi>{pick(status.labels, locale)}</bdi></Badge> : null}
          {due ? (
            <span className={styles.muted}>
              {t.rich('board.due', { date: formatDate(due, locale, { day: 'numeric', month: 'short' }), d: (c) => <bdi>{c}</bdi> })}
            </span>
          ) : null}
        </span>
      </li>
    );
  };

  return (
    <>
      {lanes.map((lane) => {
        const grouped = boardColumns(columns, lane.tasks);
        const shown = grouped.columns.map((c) => ({ id: c.column.id, label: pick(c.column.labels, locale), tasks: c.tasks }));
        if (grouped.other.length) shown.push({ id: 'other', label: t('board.other'), tasks: grouped.other });
        // Columns sit under the lane heading; without one they follow the page heading.
        const ColumnHeading = lane.name ? 'h3' : 'h2';
        return (
          <section key={lane.id} className={styles.lane}>
            {lane.name ? <h2 className={styles.laneTitle}><bdi>{lane.name}</bdi></h2> : null}
            <div className={styles.columns}>
              {shown.map((c) => (
                <div key={c.id} className={styles.column}>
                  <ColumnHeading className={styles.columnTitle}>
                    <bdi>{c.label}</bdi> <span className={styles.muted} aria-hidden="true">{c.tasks.length}</span>
                    <VisuallyHidden>{t('board.count', { count: c.tasks.length })}</VisuallyHidden>
                  </ColumnHeading>
                  {c.tasks.length ? <ul className={styles.cards}>{c.tasks.map(card)}</ul> : <p className={styles.muted}>{t('board.columnEmpty')}</p>}
                </div>
              ))}
            </div>
          </section>
        );
      })}
    </>
  );
}

import { Table } from '../../ui/Table';
import type { ViewProps } from './BoardView';
import type { Task } from './fixture';
import { formatDate, pick, timelineBar } from './logic';
import styles from './Projects.module.css';

/** One row per task: dates and dependencies as text, plus a bar placed with logical CSS so it mirrors in Arabic. */
export function TimelineView({ t, locale, data, view }: ViewProps) {
  const config = view.timeline;
  const dateOf = (task: Task, field?: string) => (field ? (task as unknown as Record<string, string | undefined>)[field] : undefined);
  const rows = data.tasks.map((task) => ({ task, start: dateOf(task, config?.startField), end: dateOf(task, config?.endField) }));
  rows.sort((a, b) => (a.start ?? '9999').localeCompare(b.start ?? '9999'));
  const backwards = (r: { start?: string; end?: string }) => Boolean(r.start && r.end && r.end < r.start);
  const sound = rows.filter((r) => !backwards(r));
  const from = sound.flatMap((r) => r.start ?? []).sort()[0];
  const to = sound.flatMap((r) => r.end ?? []).sort().at(-1);
  const day = (iso: string) => formatDate(iso, locale, { day: 'numeric', month: 'short' });
  const name = (id: string) => {
    const found = data.tasks.find((x) => x.id === id);
    return found ? pick(found.subject, locale) : id;
  };
  type Row = (typeof rows)[number];

  return (
    <Table<Row>
      caption={<bdi>{pick(view.labels, locale)}</bdi>}
      captionHidden
      rows={rows}
      rowKey={(r) => r.task.id}
      columns={[
        {
          key: 'task',
          header: t('timeline.task'),
          rowHeader: true,
          wrap: true,
          render: (r) => (
            <>
              <bdi>{pick(r.task.subject, locale)}</bdi>
              {config?.showDependencies && r.task.depends_on?.length ? (
                <span className={styles.depends}>
                  {t('timeline.dependsOn')} {r.task.depends_on.map((id) => <bdi key={id}>{name(id)}</bdi>)}
                </span>
              ) : null}
            </>
          ),
        },
        { key: 'start', header: t('timeline.start'), render: (r) => (r.start ? <bdi>{day(r.start)}</bdi> : null) },
        { key: 'end', header: t('timeline.end'), render: (r) => (r.end ? <bdi>{day(r.end)}</bdi> : null) },
        {
          key: 'span',
          header: from && to ? <><bdi>{day(from)}</bdi> {t('timeline.to')} <bdi>{day(to)}</bdi></> : t('timeline.span'),
          className: styles.span,
          render: (r) => {
            if (backwards(r)) return <span className={styles.muted}>{t('timeline.badDates')}</span>;
            if (!r.start || !r.end || !from || !to) return <span className={styles.muted}>{t('timeline.noDates')}</span>;
            const bar = timelineBar(r.start, r.end, from, to);
            return (
              <span className={styles.track} aria-hidden="true">
                <span className={styles.bar} style={{ insetInlineStart: `${bar.offset}%`, inlineSize: `${bar.size}%` }} />
              </span>
            );
          },
        },
      ]}
    />
  );
}

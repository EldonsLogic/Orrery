import { Table } from '../../ui/Table';
import type { ViewProps } from './BoardView';
import { dateOf, formatDate, pick, timelineBar } from './logic';
import styles from './Projects.module.css';

/** One row per task: dates and dependencies as text, plus a bar placed with logical CSS so it mirrors in Arabic. */
export function TimelineView({ t, locale, data, view }: ViewProps) {
  const config = view.timeline;
  const rows = data.tasks.map((task) => ({ task, start: dateOf(task, config?.startField), end: dateOf(task, config?.endField) }));
  rows.sort((a, b) => (a.start ?? '9999').localeCompare(b.start ?? '9999'));
  const backwards = (r: { start?: string; end?: string }) => Boolean(r.start && r.end && r.end < r.start);
  // Only tasks that draw a bar set the range.
  const barred = rows.filter((r) => r.start && r.end && !backwards(r));
  const from = barred.flatMap((r) => r.start ?? []).sort()[0];
  const to = barred.flatMap((r) => r.end ?? []).sort().at(-1);
  const day = (iso: string) => formatDate(iso, locale, { day: 'numeric', month: 'short' });
  const name = (id: string) => {
    const found = data.tasks.find((x) => x.id === id);
    return found ? pick(found.subject, locale) : id;
  };
  type Row = (typeof rows)[number];
  // Each name is isolated on its own, with the reader's list separators between them.
  const names = (ids: readonly string[]) =>
    new Intl.ListFormat(locale).formatToParts(ids.map(name)).map((p, i) => (p.type === 'element' ? <bdi key={i}>{p.value}</bdi> : p.value));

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
                  {/* One flex item, so the list separators stay beside their words. */}
                  <span>{t.rich('timeline.dependsOn', { list: '', l: () => <>{names(r.task.depends_on!)}</> })}</span>
                </span>
              ) : null}
            </>
          ),
        },
        { key: 'start', header: t('timeline.start'), render: (r) => (r.start ? <bdi>{day(r.start)}</bdi> : null) },
        { key: 'end', header: t('timeline.end'), render: (r) => (r.end ? <bdi>{day(r.end)}</bdi> : null) },
        {
          key: 'span',
          header: from && to ? <>{t.rich('timeline.range', { from: day(from), to: day(to), d: (c) => <bdi>{c}</bdi> })}</> : t('timeline.span'),
          className: styles.span,
          render: (r) => {
            if (backwards(r)) return <span className={styles.muted}>{t('timeline.badDates')}</span>;
            if (!r.start || !r.end || !from || !to) return <span className={styles.muted}>{t(r.start || r.end ? 'timeline.oneDate' : 'timeline.noDates')}</span>;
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

'use client';

import { useState } from 'react';
import { addMonths } from '../../ui/dateLogic';
import { Button } from '../../ui/Button';
import { VisuallyHidden } from '../../ui/VisuallyHidden';
import type { ViewProps } from './BoardView';
import type { Task } from './fixture';
import { formatDate, monthWeeks, pick, weekStartOf } from './logic';
import styles from './Projects.module.css';

/** Month grid starting on the locale's first weekday. A task shows on every day from its start to its end (end is optional in the contract). */
export function CalendarView({ t, locale, data, view }: ViewProps) {
  const startField = view.calendar?.startField ?? '';
  const endField = view.calendar?.endField ?? '';
  const field = (task: Task, key: string) => (task as unknown as Record<string, string | undefined>)[key];
  const dated = data.tasks.flatMap((task) => {
    const start = field(task, startField);
    return start ? [{ task, start, end: field(task, endField) ?? start }] : [];
  });
  // Opens on the first task's month, not on today, so the server and browser render the same thing.
  const [month, setMonth] = useState(() => `${(dated.map((d) => d.start).sort()[0] ?? '2026-01-01').slice(0, 7)}-01`);
  const weekStart = weekStartOf(locale);
  const weeks = monthWeeks(month, weekStart);
  const title = formatDate(month, locale, { month: 'long', year: 'numeric' });
  const step = (n: number) => setMonth((m) => addMonths(m, n, 'gregorian') ?? m);
  // 2026-03-01 is a Sunday.
  const weekdays = [0, 1, 2, 3, 4, 5, 6].map((i) => formatDate(`2026-03-0${((weekStart + i) % 7) + 1}`, locale, { weekday: 'short' }));

  return (
    <section className={styles.calendar}>
      <div className={styles.calendarHead}>
        <h2 className={styles.laneTitle} aria-live="polite"><bdi>{title}</bdi></h2>
        <div className={styles.switcher}>
          <Button variant="secondary" size="sm" onClick={() => step(-1)}>{t('calendar.previous')}</Button>
          <Button variant="secondary" size="sm" onClick={() => step(1)}>{t('calendar.next')}</Button>
        </div>
      </div>
      <div className={styles.scroll} role="region" aria-label={title} tabIndex={0}>
        <table className={styles.month}>
          <thead>
            <tr>{weekdays.map((w) => <th key={w} scope="col">{w}</th>)}</tr>
          </thead>
          <tbody>
            {weeks.map((week, i) => (
              <tr key={i}>
                {week.map((iso, j) => (
                  <td key={iso ?? j}>
                    {iso ? (
                      <>
                        <span aria-hidden="true" className={styles.muted}>{Number(iso.slice(8))}</span>
                        <VisuallyHidden>{formatDate(iso, locale, { weekday: 'long', day: 'numeric', month: 'long' })}</VisuallyHidden>
                        <ul className={styles.dayTasks}>
                          {dated.filter((d) => d.start <= iso && iso <= d.end).map((d) => (
                            <li key={d.task.id} className={styles.chip}><bdi>{pick(d.task.subject, locale)}</bdi></li>
                          ))}
                        </ul>
                      </>
                    ) : null}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

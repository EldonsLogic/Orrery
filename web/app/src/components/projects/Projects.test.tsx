import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import appAr from '../../../messages/ar.json';
import appEn from '../../../messages/en.json';
import contract from '../../../../../contracts/examples/blueprint-modules-minimal.json';
import ProjectsPage from '../../app/(app)/projects/page';
import { Providers } from '../Providers';
import { SessionProvider } from '../shell/SessionProvider';
import { BoardView } from './BoardView';
import { CalendarView } from './CalendarView';
import { ProjectsScreen } from './ProjectsScreen';
import { TimelineView } from './TimelineView';
import { projectsFixture as data } from './fixture';
import { boardColumns, monthWeeks, timelineBar, visibleViews, weekStartOf, formatDate } from './logic';

const leaves = (o: unknown, p = ''): Array<[string, string]> =>
  Object.entries(o as Record<string, unknown>).flatMap(([k, v]) =>
    typeof v === 'object' && v !== null ? leaves(v, `${p}${k}.`) : [[`${p}${k}`, String(v)] as [string, string]],
  );
const translator = (m: unknown) => {
  const all = new Map(leaves(m));
  return (key: string) => {
    const v = all.get(key);
    if (v === undefined) throw new Error(`missing message ${key}`);
    return v;
  };
};
const board = data.views.find((v) => v.kind === 'board')!;

describe('projects fixture follows the BPL-053 contract example', () => {
  const module = contract.modules.projects;
  it('uses the contract task statuses and views', () => {
    expect(data.taskStatuses).toEqual(module.taskStatuses);
    expect(data.views).toEqual(module.views);
  });
  it('has only known statuses, projects and dependencies', () => {
    for (const task of data.tasks) {
      expect(data.taskStatuses.map((s) => s.id)).toContain(task.status);
      expect(data.projects.map((p) => p.id)).toContain(task.project);
      for (const d of task.depends_on ?? []) expect(data.tasks.map((x) => x.id)).toContain(d);
    }
  });
});

describe('projects logic', () => {
  it('shows only the views one of the roles may see, and none by default', () => {
    const kinds = (roles: string[]) => visibleViews(data.views, roles).map((v) => v.kind);
    expect(kinds(['owner'])).toEqual(['board', 'timeline', 'calendar']);
    expect(kinds(['sales_rep'])).toEqual(['board', 'calendar']);
    expect(kinds(['accountant'])).toEqual([]);
    expect(kinds([])).toEqual([]);
  });
  it('groups statuses into columns and keeps a task with no column visible', () => {
    const stray = { ...data.tasks[0]!, id: 'stray', status: 'on_ice' };
    const { columns, other } = boardColumns(board.board!.columns, [...data.tasks, stray]);
    const doing = columns.find((c) => c.column.id === 'col_doing')!.tasks.map((t) => t.status);
    expect(new Set(doing)).toEqual(new Set(['in_progress', 'client_review']));
    expect(other.map((t) => t.id)).toEqual(['stray']);
    expect(columns.flatMap((c) => c.tasks)).toHaveLength(data.tasks.length);
  });
  it('places timeline bars as inclusive day spans', () => {
    expect(timelineBar('2026-03-01', '2026-03-05', '2026-03-01', '2026-03-10')).toEqual({ offset: 0, size: 50 });
    expect(timelineBar('2026-03-10', '2026-03-10', '2026-03-01', '2026-03-10')).toEqual({ offset: 90, size: 10 });
  });
  it('starts the week on the day the locale does', () => {
    expect(monthWeeks('2026-03-15', weekStartOf('ar'))[0]).toEqual([null, '2026-03-01', '2026-03-02', '2026-03-03', '2026-03-04', '2026-03-05', '2026-03-06']);
    expect(monthWeeks('2026-03-15', weekStartOf('en'))[0]).toEqual([null, null, null, null, null, null, '2026-03-01']);
  });
  it('builds a month grid', () => {
    const weeks = monthWeeks('2026-03-15', 0);
    expect(weeks.every((w) => w.length === 7)).toBe(true);
    expect(weeks[0]![0]).toBe('2026-03-01');
    expect(weeks.flat().filter(Boolean)).toHaveLength(31);
    expect(monthWeeks('2026-04-01', 0)[0]!.slice(0, 4)).toEqual([null, null, null, '2026-04-01']);
  });
});

describe.each([
  ['en', appEn.projects],
  ['ar', appAr.projects],
] as const)('projects screens (%s)', (locale, messages) => {
  const t = translator(messages);
  const common = { t, locale, data };
  const screen = (over: Partial<Parameters<typeof ProjectsScreen>[0]> = {}) =>
    renderToStaticMarkup(<ProjectsScreen {...common} views={data.views} {...over} />);

  it('shows the denied message and no task when no view is allowed', () => {
    const out = screen({ views: [] });
    expect(out).toContain(t('denied'));
    expect(out).not.toContain(data.tasks[0]!.subject[locale]);
  });
  it('shows the empty message when there are no tasks', () => {
    expect(screen({ data: { ...data, tasks: [] } })).toContain(t('empty'));
  });
  it('offers one button per allowed view and opens the first', () => {
    const out = screen({ views: visibleViews(data.views, ['sales_rep']) });
    expect(out.match(/aria-pressed=/g)).toHaveLength(2);
    expect(out).toContain(board.labels[locale]);
    expect(out).not.toContain(data.views.find((v) => v.kind === 'timeline')!.labels[locale]);
  });
  it('board: swimlane per project, company column and status labels, isolated task names', () => {
    const out = renderToStaticMarkup(<BoardView {...common} view={board} />);
    for (const p of data.projects) expect(out).toContain(`<bdi>${p.name[locale]}</bdi>`);
    for (const c of board.board!.columns) expect(out).toContain(c.labels[locale]);
    for (const task of data.tasks) expect(out).toContain(`<bdi>${task.subject[locale]}</bdi>`);
    expect(out).toContain(data.taskStatuses.find((s) => s.id === 'client_review')!.labels[locale]);
  });
  it('board: a task with no known project gets its own swimlane', () => {
    const loose = { ...data.tasks[0]!, id: 'loose', project: '', subject: { en: 'Loose task', ar: 'مهمة منفردة' } };
    const out = renderToStaticMarkup(<BoardView {...common} data={{ ...data, tasks: [...data.tasks, loose] }} view={board} />);
    expect(out).toContain(t('board.noProject'));
    expect(out).toContain(loose.subject[locale]);
    expect(renderToStaticMarkup(<BoardView {...common} view={board} />)).not.toContain(t('board.noProject'));
  });
  it('timeline: dates, dependencies as text, and a task without dates says so', () => {
    const view = data.views.find((v) => v.kind === 'timeline')!;
    const out = renderToStaticMarkup(<TimelineView {...common} view={view} />);
    expect(out).toContain(t('timeline.dependsOn'));
    expect(out).toContain(t('timeline.noDates'));
    expect(out).toContain('inset-inline-start:');
  });
  it('timeline: a task ending before it starts says so and draws no bar', () => {
    const view = data.views.find((v) => v.kind === 'timeline')!;
    const wrong = { ...data.tasks[0]!, start_date: '2026-03-20', end_date: '2026-03-02' };
    const out = renderToStaticMarkup(<TimelineView {...common} data={{ ...data, tasks: [wrong] }} view={view} />);
    expect(out).toContain(t('timeline.badDates'));
    expect(out).not.toContain('inline-size:');
  });
  it('calendar: week starts per locale and each day is read as a full date', () => {
    const view = data.views.find((v) => v.kind === 'calendar')!;
    const out = renderToStaticMarkup(<CalendarView {...common} view={view} />);
    const day = (iso: string, options: Intl.DateTimeFormatOptions) => formatDate(iso, locale, options);
    const first = day(locale === 'ar' ? '2026-03-07' : '2026-03-02', { weekday: 'short' });
    expect(out).toContain(`<tr><th scope="col">${first}</th>`);
    expect(out).toContain(day('2026-03-05', { weekday: 'long', day: 'numeric', month: 'long' }));
    expect(out).toContain('<span aria-hidden="true"');
  });
  it('calendar: opens on the first task month and shows each dated task', () => {
    const view = data.views.find((v) => v.kind === 'calendar')!;
    const out = renderToStaticMarkup(<CalendarView {...common} view={view} />);
    expect(out).toContain('2026');
    expect(out).toContain(t('calendar.previous'));
    for (const task of data.tasks.filter((x) => x.start_date?.startsWith('2026-03'))) expect(out).toContain(task.subject[locale]);
  });
});

describe('projects page loading state', () => {
  it('gives the spinner an accessible name', () => {
    const out = renderToStaticMarkup(
      <Providers>
        <SessionProvider initial={{ status: 'loading' }}>
          <ProjectsPage />
        </SessionProvider>
      </Providers>,
    );
    expect(out).toContain(appAr.projects.loading);
  });
});

describe('projects i18n, tokens and names', () => {
  it('has the same keys in ar and en, and Arabic text is Arabic', () => {
    expect(leaves(appAr.projects).map(([k]) => k).sort()).toEqual(leaves(appEn.projects).map(([k]) => k).sort());
    for (const [, s] of leaves(appAr.projects)) expect(s).toMatch(/[؀-ۿ]/);
  });
  it('uses tokens only in CSS and never names the engine', () => {
    const files = readdirSync(__dirname).filter((f) => !f.includes('.test.'));
    for (const f of files) {
      const text = readFileSync(join(__dirname, f), 'utf8');
      if (f.endsWith('.css')) expect(text).not.toMatch(/#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(/);
      for (const n of ['fra' + 'ppe', 'erp' + 'next']) expect(text.toLowerCase()).not.toContain(n);
    }
  });
});

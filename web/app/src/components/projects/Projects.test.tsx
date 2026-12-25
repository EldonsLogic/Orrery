import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { renderToStaticMarkup } from 'react-dom/server';
import { createTranslator } from 'next-intl';
import { describe, expect, it } from 'vitest';
import appAr from '../../../messages/ar.json';
import appEn from '../../../messages/en.json';
import contract from '../../../../../contracts/examples/blueprint-modules-minimal.json';
import ProjectsPage from '../../app/(app)/projects/page';
import { Providers } from '../Providers';
import { SessionProvider } from '../shell/SessionProvider';
import { fixtureSession } from '../../lib/session';
import { BoardView } from './BoardView';
import { CalendarView } from './CalendarView';
import { ProjectsScreen } from './ProjectsScreen';
import { TimelineView } from './TimelineView';
import { projectsFixture as data } from './fixture';
import { boardColumns, dateOf, monthWeeks, timelineBar, visibleViews, weekStartOf, formatDate, type Translate } from './logic';

const leaves = (o: unknown, p = ''): Array<[string, string]> =>
  Object.entries(o as Record<string, unknown>).flatMap(([k, v]) =>
    typeof v === 'object' && v !== null ? leaves(v, `${p}${k}.`) : [[`${p}${k}`, String(v)] as [string, string]],
  );
const translator = (locale: 'ar' | 'en') =>
  createTranslator({ locale, messages: locale === 'ar' ? appAr : appEn, namespace: 'projects', onError: (e) => { throw e; } }) as unknown as Translate;
const textOf = (html: string) => html.replace(/<[^>]+>/g, '');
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
  it('reads a date or date-time as its day, and refuses anything else', () => {
    const of = (value: unknown) => dateOf({ ...data.tasks[0]!, start_date: value as string }, 'start_date');
    for (const v of ['2026-03-03', '2026-03-03T10:00:00Z', '2026-03-03 10:00:00', '2026-03-03T10:00', '2026-03-03T23:59:59.5+03:00']) {
      expect(of(v), v).toBe('2026-03-03');
    }
    expect(of('2028-02-29')).toBe('2028-02-29');
    const bad = ['soon', 'phase 2', '2026', '2026-03', '2026-3-3', '2026-02-31', '2026-02-29', '2026-13-01', '2026-03-00',
      '2026-03-03x', '2026-03-03T', '2026-03-03 noon', '2026-03-03T25:00', '2026-03-03T10:61', '', undefined, 20260303];
    for (const v of bad) expect(of(v), String(v)).toBeUndefined();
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

describe.each(['en', 'ar'] as const)('projects screens (%s)', (locale) => {
  const t = translator(locale);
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
  it('board: swimlane per project, column and status labels, isolated task names', () => {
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
    expect(textOf(out)).toContain(locale === 'ar' ? 'تعتمد على:' : 'Depends on:');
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
    const first = day(locale === 'ar' ? '2026-12-05' : '2026-12-07', { weekday: 'short' });
    expect(out).toContain(`<tr><th scope="col">${first}</th>`);
    expect(out).toContain(day('2026-12-05', { weekday: 'long', day: 'numeric', month: 'long' }));
    expect(out).toContain('<span aria-hidden="true"');
  });
  it('calendar: opens on the first task month and shows each dated task', () => {
    const view = data.views.find((v) => v.kind === 'calendar')!;
    const out = renderToStaticMarkup(<CalendarView {...common} view={view} />);
    expect(out).toContain('2026');
    expect(out).toContain(t('calendar.previous'));
    for (const task of data.tasks.filter((x) => x.start_date?.startsWith('2026-12'))) expect(out).toContain(task.subject[locale]);
  });
});

describe.each(['en', 'ar'] as const)('projects review findings (%s)', (locale) => {
  const t = translator(locale);
  const ar = locale === 'ar';
  const common = { t, locale, data };
  const timeline = data.views.find((v) => v.kind === 'timeline')!;
  const calendar = data.views.find((v) => v.kind === 'calendar')!;
  const task = (over: object) => ({ ...data.tasks[0]!, ...over });
  const render = (view: typeof board, tasks = data.tasks) => {
    const View = view.kind === 'board' ? BoardView : view.kind === 'timeline' ? TimelineView : CalendarView;
    return renderToStaticMarkup(<View {...common} data={{ ...data, tasks }} view={view} />);
  };

  it('timeline: several dependencies are separated, each name isolated', () => {
    const [a, b] = [data.tasks[0]!, data.tasks[1]!];
    const out = render(timeline, [a, b, task({ id: 'x', depends_on: [a.id, b.id] })]);
    const names = [a.subject[locale], b.subject[locale]];
    expect(textOf(out)).toContain(new Intl.ListFormat(locale).format(names));
    for (const n of names) expect(out).toContain(`<bdi>${n}</bdi>`);
  });
  it('whole sentences: due date and date range', () => {
    const day = (iso: string) => formatDate(iso, locale, { day: 'numeric', month: 'short' });
    expect(textOf(render(board, [task({ end_date: '2026-03-03' })]))).toContain(ar ? `الاستحقاق: ${day('2026-03-03')}` : `Due ${day('2026-03-03')}`);
    expect(textOf(render(timeline, [task({})]))).toContain(ar ? `من ${day('2026-12-01')} إلى ${day('2026-12-03')}` : `${day('2026-12-01')} to ${day('2026-12-03')}`);
  });
  it('timeline: one missing date is not "no dates set", and an unreadable date is treated as missing', () => {
    const one = textOf(render(timeline, [task({ end_date: undefined })]));
    expect(one).toContain(t('timeline.oneDate'));
    expect(one).not.toContain(t('timeline.noDates'));
    const bad = render(timeline, [task({ start_date: 'soon', end_date: 'later' })]);
    expect(bad).toContain(t('timeline.noDates'));
    expect(bad).not.toContain('NaN');
    expect(() => render(calendar, [task({ start_date: 'soon' })])).not.toThrow();
  });
  it('takes a date with a time on every view', () => {
    const timed = task({ start_date: '2026-03-03T10:00:00Z', end_date: '2026-03-03 18:00:00' });
    const day = formatDate('2026-03-03', locale, { day: 'numeric', month: 'short' });
    expect(textOf(render(board, [timed]))).toContain(day);
    expect(textOf(render(timeline, [timed]))).toContain(day);
    const month = render(calendar, [timed]);
    expect(month.match(new RegExp(`_chip_[^"]*"><bdi>${timed.subject[locale]}<`, 'g'))).toHaveLength(1);
    expect(textOf(month)).not.toContain(t('calendar.undated', { count: 1 }));
  });
  it('timeline: the range comes only from tasks that have both dates', () => {
    const day = (iso: string) => formatDate(iso, locale, { day: 'numeric', month: 'short' });
    const out = textOf(render(timeline, [
      task({ id: 'a', start_date: '2026-03-20', end_date: undefined }),
      task({ id: 'b', start_date: undefined, end_date: '2026-03-02' }),
    ]));
    expect(out).toContain(t('timeline.span'));
    expect(out).not.toContain(ar ? `إلى ${day('2026-03-02')}` : `to ${day('2026-03-02')}`);
  });
  it('isolates dates, hides the bare count, and skips what has nothing to say', () => {
    const day = formatDate('2026-12-03', locale, { day: 'numeric', month: 'short' });
    expect(render(board, [task({ end_date: '2026-12-03' })])).toContain(`<bdi>${day}</bdi>`);
    expect(render(timeline, [task({})]).split('</thead>')[0]).toContain(`<bdi>${day}</bdi>`);
    expect(() => render(board, [task({ end_date: 'soon' })])).not.toThrow();
    expect(render(board)).toMatch(/<span class="[^"]*" aria-hidden="true">\d+<\/span>/);
    expect(render(calendar, [task({})])).not.toContain(t('calendar.undated', { count: 0 }));
  });
  it('timeline: the dependency sentence is one flex item, so its separators stay beside their words', () => {
    const out = render(timeline, [task({ depends_on: [data.tasks[1]!.id] })]);
    expect(out).toMatch(/class="[^"]*depends[^"]*"><span>/);
  });
  it('calendar: a backwards task shows on its start day, and undated tasks are counted', () => {
    const wrong = task({ start_date: '2026-03-20', end_date: '2026-03-02' });
    const out = render(calendar, [wrong, task({ id: 'n', start_date: undefined })]);
    expect(out).toMatch(new RegExp(`_chip_[^"]*"><bdi>${wrong.subject[locale]}<`));
    expect(textOf(out)).toContain(t('calendar.undated', { count: 1 }));
    expect(render(calendar, [task({})])).not.toContain(t('calendar.undated', { count: 1 }));
  });
  it('board: counts have words, and columns are level two when there is no swimlane', () => {
    const lanes = render(board);
    expect(lanes).toMatch(/<h3/);
    expect(textOf(lanes)).toContain(t('board.count', { count: 2 }));
    const flat = render({ ...board, board: { ...board.board!, swimlanes: undefined } });
    expect(flat).toMatch(/<h2/);
    expect(flat).not.toMatch(/<h3/);
  });
  it('keeps the page heading when denied, and words an undrawable view apart from no access', () => {
    const screen = (views: typeof data.views) => renderToStaticMarkup(<ProjectsScreen {...common} views={views} />);
    expect(screen([])).toMatch(/<h1[ >]/);
    const unknown = screen([{ ...board, kind: 'gantt' }]);
    expect(unknown).toContain(t('noViews'));
    expect(unknown).not.toContain(t('denied'));
  });
});

describe.each(['en', 'ar'] as const)('projects design pass (%s)', (locale) => {
  const t = translator(locale);
  const screen = (views: typeof data.views) => renderToStaticMarkup(<ProjectsScreen t={t} locale={locale} data={data} views={views} />);

  it('uses one title block, with the sample notice, and the same heading when denied', () => {
    const heading = /<h1 class="[^"]*heading[^"]*">/;
    expect(screen(data.views)).toMatch(heading);
    expect(screen(data.views)).toMatch(new RegExp(`<header[^>]*>.*${t('sampleNotice')}.*</header>`));
    expect(screen([])).toMatch(heading);
  });
  it('switches views with a segmented control, one pressed', () => {
    const out = screen(data.views);
    expect(out.match(/<button type="button" class="[^"]*view[^"]*" aria-pressed=/g)).toHaveLength(data.views.length);
    expect(out.match(/aria-pressed="true"/g)).toHaveLength(1);
  });
});

describe('projects page role check', () => {
  const page = (roles: string[]) => {
    if (fixtureSession.status !== 'ready') throw new Error('fixture session');
    return renderToStaticMarkup(
      <Providers>
        <SessionProvider initial={{ ...fixtureSession, claims: { ...fixtureSession.claims, roles } }}>
          <ProjectsPage />
        </SessionProvider>
      </Providers>,
    );
  };
  it('gives each role only its views, and nothing to a role on none', () => {
    const sales = page(['sales_rep']);
    expect(sales).toContain(board.labels.ar);
    expect(sales).not.toContain(data.views.find((v) => v.kind === 'timeline')!.labels.ar);
    const none = page(['accountant']);
    expect(none).toContain(appAr.projects.denied);
    for (const x of data.tasks) expect(none).not.toContain(x.subject.ar);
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
      if (f.endsWith('.css')) {
        expect(text).not.toMatch(/#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(/);
        expect(text).not.toMatch(new RegExp('font-' + 'family:(?!\\s*var\\()'));
      }
      for (const n of ['fra' + 'ppe', 'erp' + 'next']) expect(text.toLowerCase()).not.toContain(n);
    }
  });
});

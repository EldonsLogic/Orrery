// Synthetic projects data in the shape of `modules.projects` (BPL-053, contracts/blueprint-modules.md).
// Statuses and views copy contracts/examples/blueprint-modules-minimal.json; a test keeps them equal.
// Projects and tasks are invented. No money, rates or customer fields: those are engine-owned.
export type Labels = { ar: string; en: string };
export type TaskStatus = { id: string; engineStatus: string; labels: Labels };
export type BoardColumn = { id: string; statuses: string[]; labels: Labels };
export type ProjectView = {
  id: string;
  kind: string;
  concept: string;
  visibleToRoles: string[];
  labels: Labels;
  board?: { columns: BoardColumn[]; swimlanes?: string };
  timeline?: { startField: string; endField: string; showDependencies?: boolean };
  calendar?: { startField: string; endField?: string };
};
export type Project = { id: string; name: Labels };
export type Task = {
  id: string;
  subject: Labels;
  project: string;
  status: string;
  start_date?: string;
  end_date?: string;
  depends_on?: string[];
};
export type ProjectsData = { taskStatuses: TaskStatus[]; views: ProjectView[]; projects: Project[]; tasks: Task[] };

const task = (id: string, project: string, status: string, en: string, ar: string, start?: string, end?: string, depends_on?: string[]): Task => ({
  id,
  project,
  status,
  subject: { en, ar },
  ...(start ? { start_date: start } : {}),
  ...(end ? { end_date: end } : {}),
  ...(depends_on ? { depends_on } : {}),
});

export const projectsFixture: ProjectsData = {
  taskStatuses: [
    { id: 'to_do', engineStatus: 'open', labels: { ar: 'للتنفيذ', en: 'To do' } },
    { id: 'in_progress', engineStatus: 'working', labels: { ar: 'قيد التنفيذ', en: 'In progress' } },
    { id: 'client_review', engineStatus: 'pending_review', labels: { ar: 'مراجعة العميل', en: 'Client review' } },
    { id: 'done', engineStatus: 'completed', labels: { ar: 'منجز', en: 'Done' } },
  ],
  views: [
    {
      id: 'task_board',
      kind: 'board',
      concept: 'task',
      visibleToRoles: ['owner', 'sales_rep'],
      labels: { ar: 'لوحة المهام', en: 'Task board' },
      board: {
        columns: [
          { id: 'col_to_do', statuses: ['to_do'], labels: { ar: 'للتنفيذ', en: 'To do' } },
          { id: 'col_doing', statuses: ['in_progress', 'client_review'], labels: { ar: 'جارٍ', en: 'Doing' } },
          { id: 'col_done', statuses: ['done'], labels: { ar: 'منجز', en: 'Done' } },
        ],
        swimlanes: 'project',
      },
    },
    {
      id: 'task_timeline',
      kind: 'timeline',
      concept: 'task',
      visibleToRoles: ['owner'],
      labels: { ar: 'الجدول الزمني', en: 'Timeline' },
      timeline: { startField: 'start_date', endField: 'end_date', showDependencies: true },
    },
    {
      id: 'task_calendar',
      kind: 'calendar',
      concept: 'task',
      visibleToRoles: ['owner', 'sales_rep'],
      labels: { ar: 'التقويم', en: 'Calendar' },
      calendar: { startField: 'start_date', endField: 'end_date' },
    },
  ],
  projects: [
    { id: 'PRJ-001', name: { en: 'Showroom fit-out', ar: 'تجهيز صالة العرض' } },
    { id: 'PRJ-002', name: { en: 'Online catalogue', ar: 'الكتالوج الإلكتروني' } },
  ],
  tasks: [
    task('TSK-001', 'PRJ-001', 'done', 'Measure the site', 'قياس الموقع', '2026-03-01', '2026-03-03'),
    task('TSK-002', 'PRJ-001', 'client_review', 'Approve the floor plan', 'اعتماد المخطط', '2026-03-04', '2026-03-09', ['TSK-001']),
    task('TSK-003', 'PRJ-001', 'in_progress', 'Order shelving', 'طلب الأرفف', '2026-03-10', '2026-03-17', ['TSK-002']),
    task('TSK-004', 'PRJ-001', 'to_do', 'Install lighting', 'تركيب الإنارة', '2026-03-18', '2026-03-24', ['TSK-003']),
    task('TSK-005', 'PRJ-002', 'in_progress', 'Photograph products', 'تصوير المنتجات', '2026-03-08', '2026-03-12'),
    task('TSK-006', 'PRJ-002', 'to_do', 'Write product descriptions', 'كتابة أوصاف المنتجات', '2026-03-15', '2026-03-26', ['TSK-005']),
    task('TSK-007', 'PRJ-002', 'to_do', 'Collect feedback', 'جمع الملاحظات'),
  ],
};

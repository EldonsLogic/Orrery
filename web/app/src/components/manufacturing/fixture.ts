// WEB-033: synthetic manufacturing data shaped by the BPL-054 contract (contracts/blueprint-modules.md, module
// `manufacturing`). The module configuration mirrors contracts/examples/blueprint-modules-minimal.json (a test checks
// it). Invented items; never real data. Quantities are decimal strings as stored; the screens compute nothing, and
// there is no cost, rate or valuation field: those are the engine's alone (rigid zone).

export type Labels = { ar: string; en: string };
/** The contract's work order statuses, Draft to Completed, then Stopped, Closed and Cancelled. */
export const workOrderStatuses = ['draft', 'not_started', 'in_progress', 'completed', 'stopped', 'closed', 'cancelled'] as const;
export type WorkOrderStatus = (typeof workOrderStatuses)[number];
export type Unit = 'piece' | 'kg' | 'litre' | 'metre';

export type Item = { id: string; code: string; name: Labels; unit: Unit };
export type BomLine = { itemId: string; quantity: string; /** A sub-assembly with its own BOM (bom.multiLevel). */ bomId?: string };
export type BomOperation = { operationId: string; workstationId: string; minutes: string };
export type Bom = { id: string; code: string; itemId: string; quantity: string; lines: BomLine[]; operations: BomOperation[] };
export type Material = { itemId: string; required: string; transferred: string };
// The job card states are this fixture's own: the contract names the record, not its states.
export type JobCard = { id: string; code: string; operationId: string; workstationId: string; status: 'open' | 'in_progress' | 'completed'; quantity: string; completed: string };
export type WorkOrder = {
  id: string;
  code: string;
  bomId: string;
  status: WorkOrderStatus;
  quantity: string;
  produced: string;
  /** Planned start, ISO date. */
  start: string;
  materials: Material[];
  jobCards: JobCard[];
};

export const manufacturing = {
  roles: { manage: ['owner'] } as { manage: string[]; work?: string[]; view?: string[] },
  bom: { multiLevel: true, withOperations: true },
  operations: { enabled: true, jobCards: true },
};

/**
 * Deny by default: only the roles the module lists see its screens. The real check is the gateway's: listing a role
 * grants nothing, and the live screen shows each table only with `read` on that entity.
 */
export const maySee = (roleIds: readonly string[]): boolean =>
  [...manufacturing.roles.manage, ...(manufacturing.roles.work ?? []), ...(manufacturing.roles.view ?? [])].some((r) => roleIds.includes(r));

export const items: readonly Item[] = [
  { id: 'table', code: 'FG-001', name: { en: 'Steel work table', ar: 'طاولة عمل من الفولاذ' }, unit: 'piece' },
  { id: 'frame', code: 'SA-001', name: { en: 'Welded table frame', ar: 'هيكل طاولة ملحوم' }, unit: 'piece' },
  { id: 'shelf', code: 'FG-002', name: { en: 'Storage shelf unit', ar: 'وحدة رفوف تخزين' }, unit: 'piece' },
  { id: 'tube', code: 'RM-001', name: { en: 'Steel tube', ar: 'أنبوب فولاذي' }, unit: 'metre' },
  { id: 'sheet', code: 'RM-002', name: { en: 'Steel sheet panel', ar: 'لوح فولاذي' }, unit: 'piece' },
  { id: 'paint', code: 'RM-003', name: { en: 'Powder paint', ar: 'طلاء بودرة' }, unit: 'kg' },
  { id: 'foot', code: 'RM-004', name: { en: 'Adjustable foot', ar: 'قاعدة قابلة للضبط' }, unit: 'piece' },
];

export const operations: ReadonlyArray<{ id: string; labels: Labels }> = [
  { id: 'weld', labels: { en: 'Welding', ar: 'اللحام' } },
  { id: 'coat', labels: { en: 'Painting', ar: 'الطلاء' } },
  { id: 'assemble', labels: { en: 'Assembly', ar: 'التجميع' } },
];

export const workstations: ReadonlyArray<{ id: string; labels: Labels }> = [
  { id: 'welding_bay', labels: { en: 'Welding bay', ar: 'ورشة اللحام' } },
  { id: 'paint_booth', labels: { en: 'Paint booth', ar: 'كابينة الطلاء' } },
  { id: 'assembly_line', labels: { en: 'Assembly line', ar: 'خط التجميع' } },
];

export const boms: readonly Bom[] = [
  {
    id: 'bom-table', code: 'BOM-0001', itemId: 'table', quantity: '1',
    lines: [
      { itemId: 'frame', quantity: '1', bomId: 'bom-frame' },
      { itemId: 'sheet', quantity: '1' },
      { itemId: 'foot', quantity: '4' },
    ],
    operations: [{ operationId: 'assemble', workstationId: 'assembly_line', minutes: '25' }],
  },
  {
    id: 'bom-frame', code: 'BOM-0002', itemId: 'frame', quantity: '1',
    lines: [
      { itemId: 'tube', quantity: '6.5' },
      { itemId: 'paint', quantity: '0.4' },
    ],
    operations: [
      { operationId: 'weld', workstationId: 'welding_bay', minutes: '40' },
      { operationId: 'coat', workstationId: 'paint_booth', minutes: '20' },
    ],
  },
  {
    id: 'bom-shelf', code: 'BOM-0003', itemId: 'shelf', quantity: '1',
    lines: [
      { itemId: 'tube', quantity: '8.0' },
      { itemId: 'sheet', quantity: '4' },
    ],
    operations: [],
  },
];

export const workOrders: readonly WorkOrder[] = [
  {
    id: 'wo-1', code: 'WO-0001', bomId: 'bom-frame', status: 'in_progress', quantity: '20', produced: '8', start: '2026-12-06',
    materials: [
      { itemId: 'tube', required: '130.0', transferred: '130.0' },
      { itemId: 'paint', required: '8.0', transferred: '3.2' },
    ],
    jobCards: [
      { id: 'jc-1', code: 'JC-0001', operationId: 'weld', workstationId: 'welding_bay', status: 'completed', quantity: '20', completed: '20' },
      { id: 'jc-2', code: 'JC-0002', operationId: 'coat', workstationId: 'paint_booth', status: 'in_progress', quantity: '20', completed: '8' },
    ],
  },
  {
    id: 'wo-2', code: 'WO-0002', bomId: 'bom-table', status: 'not_started', quantity: '20', produced: '0', start: '2026-12-14',
    materials: [
      { itemId: 'frame', required: '20', transferred: '0' },
      { itemId: 'sheet', required: '20', transferred: '0' },
      { itemId: 'foot', required: '80', transferred: '0' },
    ],
    jobCards: [{ id: 'jc-3', code: 'JC-0003', operationId: 'assemble', workstationId: 'assembly_line', status: 'open', quantity: '20', completed: '0' }],
  },
  {
    id: 'wo-3', code: 'WO-0003', bomId: 'bom-shelf', status: 'completed', quantity: '12', produced: '12', start: '2026-11-29',
    materials: [
      { itemId: 'tube', required: '96.0', transferred: '96.0' },
      { itemId: 'sheet', required: '48', transferred: '48' },
    ],
    jobCards: [],
  },
  { id: 'wo-4', code: 'WO-0004', bomId: 'bom-shelf', status: 'draft', quantity: '5', produced: '0', start: '2026-12-21', materials: [], jobCards: [] },
];

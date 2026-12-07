// Synthetic rows for the template screen. Invented names and references; never real data.
export type TemplateRow = { id: string; name: string; status: 'draft' | 'active' };

export const templateRows: readonly TemplateRow[] = [
  { id: 'TPL-001', name: 'Sample record one', status: 'draft' },
  { id: 'TPL-002', name: 'Sample record two', status: 'active' },
];

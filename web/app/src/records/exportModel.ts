// Bulk export view model (WEB-024): the columns and rows the caller may see, as text. Pure.
// Hidden fields (field_access, any of the caller's roles) never appear. No list tool for the caller means no export.
import { hiddenFields, toolFor, usable } from './access';
import { toCsv } from './csv';
import { pick } from './labels';
import type { Caller, FieldDef, Money, RecordsData } from './types';

export type ExportModel = {
  entityId: string;
  title: string;
  fileName: string;
  headers: ReadonlyArray<string>;
  rows: ReadonlyArray<ReadonlyArray<string>>;
  csv: string;
};

/** `words`: what a yes/no field says on the screen. A choice and a yes/no are written as the screen words them, and the import takes
 * them back (importModel.ts). A linked record is written by its number, which the import needs, where the screen shows its name. */
export function buildExportModel(
  data: RecordsData, entityId: string, caller: Caller, locale: string, idHeader: string, words: { yes: string; no: string },
): ExportModel | null {
  const entity = data.entities.find((e) => e.id === entityId);
  const list = toolFor(data.tools, entityId, 'list');
  if (!entity || !usable(list, caller)) return null;
  const hidden = hiddenFields([list, toolFor(data.tools, entityId, 'get'), toolFor(data.tools, entityId, 'export')], caller);
  const fields = entity.fields.filter((f) => !hidden.has(f.id) && f.type !== 'attachment');
  const cell = (f: FieldDef, v: unknown): string => {
    if (v === undefined || v === null) return '';
    if (typeof v === 'object') return (v as Money).value ?? '';
    if (f.type === 'boolean') return String(v) === 'true' ? words.yes : words.no;
    if (f.type === 'select') return pick(f.options?.find((o) => o.value === String(v))?.labels, locale, String(v));
    return String(v);
  };
  const records = data.rows[entityId] ?? [];
  // A field that holds the record's own number (a customer code) stands for it: the number is not written twice.
  const own = records.length > 0 ? fields.find((f) => records.every((r) => String(r[f.id]) === r.id)) : undefined;
  const shown = own ? [own, ...fields.filter((f) => f !== own)] : fields;
  const headers = [...(own ? [] : [idHeader]), ...shown.map((f) => pick(f.labels, locale, f.id))];
  const rows = records.map((r) => [...(own ? [] : [r.id]), ...shown.map((f) => cell(f, r[f.id]))]);
  return { entityId, title: pick(entity.labels, locale, entity.id), fileName: `${entityId}.csv`, headers, rows, csv: toCsv([headers, ...rows]) };
}

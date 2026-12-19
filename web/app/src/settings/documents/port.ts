/**
 * Document templates settings port (WEB-009). The screen talks only to this interface; the real adapter
 * calls the gateway (tenant settings tool) once it exists, and the server re-validates everything here.
 *
 * The settings mirror the Blueprint contract `branding.documentHeader` (contracts/blueprint.schema.json):
 * tenant-wide, not per template. A tenant may change the logo position (logical start/center/end, flips in RTL),
 * whether the primary colour marks table headers (`accentOnDocuments`, a boolean, never a colour value) and a
 * bilingual footer text ({ar, en}). Nothing else. The compliance layout (LOCKED_REGIONS, mirrored from the
 * engine's locked document kinds, ERP-016) is shown read-only and has no field in these types. The footer
 * is a locked region on every kind (document reference and the entitlement-gated mark); the tenant text is a
 * smaller slot inside it.
 */
import { plainText } from '../../factory/text';

/** Document kinds shown in the preview. The settings apply to all of them. */
export const TEMPLATE_KINDS = ['tax_invoice', 'quote', 'purchase_order'] as const;
export type TemplateKind = (typeof TEMPLATE_KINDS)[number];
/** Logical positions in the header: start is the left in English and the right in Arabic (contract logoPosition). */
export const LOGO_PLACEMENTS = ['start', 'center', 'end'] as const;
export type LogoPlacement = (typeof LOGO_PLACEMENTS)[number];
export const FOOTER_MAX = 200;
export const FOOTER_LOCALES = ['ar', 'en'] as const;
export type FooterText = { ar: string; en: string };

/** What is stored and sent to the gateway: the contract's `branding.documentHeader` subset. `footerText` is omitted when empty in both languages (the schema needs at least one character per locale when present). */
export type StoredDocumentTemplates = { logoPosition: LogoPlacement; accentOnDocuments: boolean; footerText?: FooterText };
export type DocumentTemplatesSettings = { logoPosition: LogoPlacement; accentOnDocuments: boolean; footerText: FooterText };
export type SaveResult = { ok: true } | { ok: false; code: 'forbidden' | 'invalid' | 'failed' };

/** Sample buyers for the tax invoice check. The id says which fixture is meant; the verdict comes from the port. */
export const BUYER_SAMPLES = ['valid', 'missing', 'invalid'] as const;
export type BuyerSample = (typeof BUYER_SAMPLES)[number];
/**
 * PROVISIONAL: these four codes exist only in this UI. No engine function or contract emits them yet, so the fake port
 * below only simulates them. The real `missing` code must map to the engine's existing refusal of a standard tax invoice
 * with no buyer VAT number (apps/engine/.../tests/test_erp_016_branded_templates.py:2839, print_formats/bilingual_tax_invoice.py:1846).
 * Open: no plan row owns the follow-up verdict contract or the Tier 3 print gate yet (ERP-016 is done); Eldon decides the row.
 * `unavailable` is the UI's own fail-closed code. Only `ok` is a pass; the UI blocks nothing.
 */
export const BUYER_VAT_CODES = ['ok', 'missing', 'invalid', 'unavailable'] as const;
export type BuyerVatCode = (typeof BUYER_VAT_CODES)[number];

export interface DocumentTemplatesPort {
  /** Returns the verdict code for a sample buyer's VAT number (the fake port simulates it; the real adapter maps the engine's refusal, see above). The UI never inspects a number or a label. */
  checkBuyerVat(sample: BuyerSample): Promise<BuyerVatCode>;
  load(): Promise<DocumentTemplatesSettings>;
  /** An adapter sends `toStored(settings)`: the footer is omitted when both languages are empty. */
  save(settings: DocumentTemplatesSettings): Promise<SaveResult>;
}

/** Region names in document order, from the engine's locked document kinds (document_layout.py). The footer is locked and last. */
export const LOCKED_REGIONS: Record<TemplateKind, ReadonlyArray<string>> = {
  tax_invoice: ['header', 'seller', 'buyer', 'lines', 'totals', 'qr', 'footer'],
  quote: ['header', 'seller', 'buyer', 'lines', 'totals', 'terms', 'footer'],
  purchase_order: ['header', 'buyer', 'supplier', 'delivery', 'lines', 'totals', 'terms', 'footer'],
};

export const DEFAULT_TEMPLATES: DocumentTemplatesSettings = { logoPosition: 'start', accentOnDocuments: false, footerText: { ar: '', en: '' } };

/** Per-locale footer check: plain text (no control or bidi characters) within the limit. */
export const footerLocaleOk = (v: unknown): boolean => typeof v === 'string' && v.length <= FOOTER_MAX && plainText(v, FOOTER_MAX) === v;

/**
 * Same rule the server applies: known position, boolean accent flag, and a footer that is either empty in both
 * languages (no footer text) or filled in both (the contract's localizedText needs ar and en), each plain text.
 */
export function checkTemplate(t: DocumentTemplatesSettings): boolean {
  const f = t?.footerText;
  if (!f || typeof f !== 'object') return false;
  const filled = FOOTER_LOCALES.filter((l) => typeof f[l] === 'string' && f[l] !== '').length;
  return (
    (LOGO_PLACEMENTS as ReadonlyArray<string>).includes(t.logoPosition) &&
    typeof t.accentOnDocuments === 'boolean' &&
    FOOTER_LOCALES.every((l) => footerLocaleOk(f[l])) &&
    (filled === 0 || filled === FOOTER_LOCALES.length)
  );
}

/** The persisted shape of the editor's settings: no `footerText` at all when both inputs are empty. */
export const toStored = (s: DocumentTemplatesSettings): StoredDocumentTemplates => {
  const { footerText, ...rest } = s;
  return footerText.ar === '' && footerText.en === '' ? rest : { ...rest, footerText: { ar: footerText.ar, en: footerText.en } };
};
export const fromStored = (s: StoredDocumentTemplates): DocumentTemplatesSettings => ({ ...s, footerText: s.footerText ?? { ar: '', en: '' } });

/** Asks the port and fails closed: an error or any code outside the list becomes `unavailable` (never a pass). TODO real adapter: a call that never settles must time out into `unavailable`. */
export async function checkBuyerVat(port: DocumentTemplatesPort, sample: BuyerSample): Promise<BuyerVatCode> {
  try {
    const code = await port.checkBuyerVat(sample);
    return (BUYER_VAT_CODES as ReadonlyArray<unknown>).includes(code) ? code : 'unavailable';
  } catch {
    return 'unavailable';
  }
}

/** Keeps only the newest check: an older answer that arrives late resolves to `null` and must be dropped. */
export function createLatestBuyerVatCheck(port: DocumentTemplatesPort): (sample: BuyerSample) => Promise<BuyerVatCode | null> {
  let latest = 0;
  return async (sample) => {
    const mine = ++latest;
    const code = await checkBuyerVat(port, sample);
    return mine === latest ? code : null;
  };
}

/** In-memory fake for tests and the fixture screen. Nothing leaves the browser. */
export function createFakeDocumentTemplatesPort(initial: DocumentTemplatesSettings = DEFAULT_TEMPLATES): DocumentTemplatesPort & { saved: StoredDocumentTemplates[] } {
  let current = toStored(initial);
  const saved: StoredDocumentTemplates[] = [];
  return {
    saved,
    checkBuyerVat: async (sample) => (sample === 'valid' ? 'ok' : sample),
    load: async () => fromStored(current),
    save: async (s) => {
      if (!checkTemplate(s)) return { ok: false, code: 'invalid' };
      current = toStored(s);
      saved.push(current);
      return { ok: true };
    },
  };
}

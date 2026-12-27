/**
 * Document templates settings port (WEB-009, contracts/document-templates.md). The screen talks only to this interface:
 * `createHttpDocumentTemplatesPort` (httpPort.ts) calls our own service, the fake below serves tests and the demo. The
 * server checks everything here again and decides who may change the settings.
 *
 * The settings are the Blueprint contract's `branding.documentHeader` and the id of a logo that only the documents use.
 * They hold for the whole company, not per template. The compliance layout (LOCKED_REGIONS, mirrored from the locked
 * document kinds, ERP-016) is shown read-only and has no field in these types. The footer is a locked region on every
 * kind (document reference and the entitlement-gated mark); the company's text is a smaller slot inside it.
 */
import { FOOTER_MAX, isFooterLine } from './footer';

export { FOOTER_MAX };

/** Document kinds shown in the preview. The settings apply to all of them. */
export const TEMPLATE_KINDS = ['tax_invoice', 'quote', 'purchase_order'] as const;
export type TemplateKind = (typeof TEMPLATE_KINDS)[number];
/** Logical positions in the header: start is the left in English and the right in Arabic (contract logoPosition). */
export const LOGO_PLACEMENTS = ['start', 'center', 'end'] as const;
export type LogoPlacement = (typeof LOGO_PLACEMENTS)[number];
export const FOOTER_LOCALES = ['ar', 'en'] as const;
export type FooterText = { ar: string; en: string };

type Header = { showLogo: boolean; logoPosition: LogoPlacement; showAddress: boolean; accentOnDocuments: boolean };
/** What is sent and stored, `settings` of the contract. `footerText` is left out when it is empty in both languages. */
export type StoredDocumentTemplates = { documentHeader: Header & { footerText?: FooterText }; logoAssetId: string | null };
/** What the editor holds. `showAddress` has no control here yet: it goes back as it came. */
export type DocumentTemplatesSettings = Header & { footerText: FooterText; logoAssetId: string | null };
/** `version` goes back with a save, so a save made from an older version is refused instead of overwriting a newer one. */
export type SavedTemplates = { version: number; mayChange: boolean; settings: DocumentTemplatesSettings };

export const SAVE_REFUSALS = ['forbidden', 'conflict', 'invalid', 'logo', 'logoType', 'session', 'wait', 'failed'] as const;
export type SaveRefusal = (typeof SAVE_REFUSALS)[number];
export type SaveResult = { ok: true; saved: SavedTemplates } | { ok: false; code: SaveRefusal };

/** Why the settings could not be read: the sign-in ended, or anything else. */
export class LoadRefused extends Error {
  constructor(readonly code: 'session' | 'failed') {
    super('document templates unavailable');
  }
}

/** Made-up invoices the fake port answers for. */
export const BUYER_SAMPLES = ['valid', 'missing', 'invalid'] as const;
export type BuyerSample = (typeof BUYER_SAMPLES)[number];
/** The verdicts of the server's check (contract section 4), then the reasons why there is none. Only the first two let an invoice be printed. */
export const PRINTABLE = ['ok', 'not_needed'] as const;
export const VERDICTS = [...PRINTABLE, 'missing', 'invalid', 'type_unknown', 'country_closed', 'unavailable'] as const;
export const BUYER_VAT_CODES = [...VERDICTS, 'not_found', 'session', 'wait'] as const;
export type BuyerVatCode = (typeof BUYER_VAT_CODES)[number];
export const isPrintable = (code: BuyerVatCode) => (PRINTABLE as ReadonlyArray<string>).includes(code);

export interface DocumentTemplatesPort {
  /** The invoices to choose from. Without it the person types an invoice number. */
  samples?: ReadonlyArray<BuyerSample>;
  /** The server's verdict on one invoice, from the invoice's own data. The UI never inspects a number or a label. */
  checkBuyerVat(invoiceId: string): Promise<BuyerVatCode>;
  /** Rejects with `LoadRefused`. */
  load(): Promise<SavedTemplates>;
  save(settings: DocumentTemplatesSettings, version: number): Promise<SaveResult>;
}

/** Region names in document order, from the engine's locked document kinds (document_layout.py). The footer is locked and last. */
export const LOCKED_REGIONS: Record<TemplateKind, ReadonlyArray<string>> = {
  tax_invoice: ['header', 'seller', 'buyer', 'lines', 'totals', 'qr', 'footer'],
  quote: ['header', 'seller', 'buyer', 'lines', 'totals', 'terms', 'footer'],
  purchase_order: ['header', 'buyer', 'supplier', 'delivery', 'lines', 'totals', 'terms', 'footer'],
};

export const DEFAULT_TEMPLATES: DocumentTemplatesSettings = {
  showLogo: true, logoPosition: 'start', showAddress: true, accentOnDocuments: false, footerText: { ar: '', en: '' }, logoAssetId: null,
};

/** An empty field or one visible line of plain text. */
export const footerLocaleOk = (v: unknown): boolean => v === '' || isFooterLine(v);

/**
 * Same rule the server applies: known position, boolean flags, and a footer that is either empty in both
 * languages (no footer text) or filled in both (the contract's localizedText needs ar and en), each plain text.
 */
export function checkTemplate(t: DocumentTemplatesSettings): boolean {
  const f = t?.footerText;
  if (!f || typeof f !== 'object') return false;
  return (
    (LOGO_PLACEMENTS as ReadonlyArray<string>).includes(t.logoPosition) &&
    [t.showLogo, t.showAddress, t.accentOnDocuments].every((v) => typeof v === 'boolean') &&
    (t.logoAssetId === null || typeof t.logoAssetId === 'string') &&
    (FOOTER_LOCALES.every((l) => f[l] === '') || FOOTER_LOCALES.every((l) => isFooterLine(f[l])))
  );
}

/** The contract's shape of the editor's settings: no `footerText` at all when both inputs are empty. */
export const toStored = (s: DocumentTemplatesSettings): StoredDocumentTemplates => {
  const { footerText, logoAssetId, showLogo, logoPosition, showAddress, accentOnDocuments } = s;
  const header = { showLogo, logoPosition, showAddress, accentOnDocuments };
  return { documentHeader: footerText.ar === '' && footerText.en === '' ? header : { ...header, footerText: { ar: footerText.ar, en: footerText.en } }, logoAssetId };
};
export const fromStored = ({ documentHeader, logoAssetId }: StoredDocumentTemplates): DocumentTemplatesSettings => ({
  ...documentHeader, footerText: documentHeader.footerText ?? { ar: '', en: '' }, logoAssetId,
});

/** Asks the port and fails closed: an error or any code outside the list becomes `unavailable` (never a pass). The real port ends every call within its own time limit. */
export async function checkBuyerVat(port: DocumentTemplatesPort, invoiceId: string): Promise<BuyerVatCode> {
  try {
    const code = await port.checkBuyerVat(invoiceId);
    return (BUYER_VAT_CODES as ReadonlyArray<unknown>).includes(code) ? code : 'unavailable';
  } catch {
    return 'unavailable';
  }
}

/** Keeps only the newest check: an older answer that arrives late resolves to `null` and must be dropped. */
export function createLatestBuyerVatCheck(port: DocumentTemplatesPort): (invoiceId: string) => Promise<BuyerVatCode | null> {
  let latest = 0;
  return async (invoiceId) => {
    const mine = ++latest;
    const code = await checkBuyerVat(port, invoiceId);
    return mine === latest ? code : null;
  };
}

/** In-memory fake for tests and the demo. Nothing leaves the browser. It keeps the version rule of the real one. */
export function createFakeDocumentTemplatesPort(
  initial: DocumentTemplatesSettings = DEFAULT_TEMPLATES,
  mayChange = true,
): DocumentTemplatesPort & { saved: StoredDocumentTemplates[] } {
  let current = toStored(initial);
  const saved: StoredDocumentTemplates[] = [];
  const state = (): SavedTemplates => ({ version: saved.length, mayChange, settings: fromStored(current) });
  return {
    saved,
    samples: BUYER_SAMPLES,
    checkBuyerVat: async (id) => (id === 'valid' ? 'ok' : id === 'missing' || id === 'invalid' ? id : 'not_found'),
    load: async () => state(),
    save: async (s, version) => {
      if (!mayChange) return { ok: false, code: 'forbidden' };
      if (version !== saved.length) return { ok: false, code: 'conflict' };
      if (!checkTemplate(s)) return { ok: false, code: 'invalid' };
      current = toStored(s);
      saved.push(current);
      return { ok: true, saved: state() };
    },
  };
}

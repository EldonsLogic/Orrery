import { isMatch, isObject, isOneOf, requestJson, type HttpOptions } from '../../lib/liveData';
import { checkTemplate, fromStored, isPrintable, LoadRefused, toStored, VERDICTS, type BuyerVatCode, type DocumentTemplatesPort, type SavedTemplates, type SaveRefusal, type StoredDocumentTemplates } from './port';

// Served by services/operate/doctemplates (contracts/document-templates.md), off in deployed environments (ADR-0162). Bodies are untrusted and checked whole: one bad part refuses all, except the words of a footer (below).
export const SETTINGS_PATH = '/v1/settings/document-templates';
export const CHECK_PATH = '/v1/documents/print-check';

export const CODES = ['DTP-001', 'DTP-002', 'DTP-003', 'DTP-004', 'DTP-005', 'DTP-006', 'DTP-007'];
// A code that is not here is `failed`: nothing was saved, or the answer was lost and the same save may be sent again.
const REFUSALS: Partial<Record<string, SaveRefusal>> = {
  'DTP-001': 'forbidden', 'DTP-002': 'conflict', 'DTP-003': 'invalid', 'DTP-004': 'logo', 'DTP-005': 'logoType', denied: 'session', rate_limited: 'wait',
};
const NO_VERDICT: Partial<Record<string, BuyerVatCode>> = { 'DTP-007': 'not_found', denied: 'session', rate_limited: 'wait' };

const hasOnly = (v: unknown, keys: ReadonlyArray<string>, optional: ReadonlyArray<string> = []): v is Record<string, unknown> =>
  isObject(v) && keys.every((k) => Object.hasOwn(v, k)) && Object.keys(v).every((k) => keys.includes(k) || optional.includes(k));

const isStored = (v: unknown): v is StoredDocumentTemplates =>
  hasOnly(v, ['documentHeader', 'logoAssetId']) &&
  hasOnly(v.documentHeader, ['showLogo', 'logoPosition', 'showAddress', 'accentOnDocuments'], ['footerText']) &&
  (v.documentHeader.footerText === undefined || (hasOnly(v.documentHeader.footerText, ['ar', 'en']) && Object.values(v.documentHeader.footerText).every((text) => typeof text === 'string'))) &&
  (v.logoAssetId === null || isMatch(v.logoAssetId, /^[a-z0-9][a-z0-9-]{7,63}$/)) &&
  // A stored footer that this page would refuse still loads: the field marks it, and saving stays off until it is right.
  checkTemplate({ ...fromStored(v as StoredDocumentTemplates), footerText: { ar: '', en: '' } });

const savedOf = (b: unknown): SavedTemplates | null =>
  hasOnly(b, ['version', 'mayChange', 'settings']) && Number.isSafeInteger(b.version) && (b.version as number) >= 0 && typeof b.mayChange === 'boolean' && isStored(b.settings)
    ? { version: b.version as number, mayChange: b.mayChange, settings: fromStored(b.settings) }
    : null;

export function createHttpDocumentTemplatesPort(opts: HttpOptions = {}): DocumentTemplatesPort {
  return {
    async load() {
      const a = await requestJson(SETTINGS_PATH, opts, CODES);
      const saved = a.ok ? savedOf(a.body) : null;
      if (saved) return saved;
      throw new LoadRefused(!a.ok && a.code === 'denied' ? 'session' : 'failed');
    },
    async save(settings, version) {
      const a = await requestJson(SETTINGS_PATH, opts, CODES, { expectedVersion: version, settings: toStored(settings) });
      if (!a.ok) return { ok: false, code: REFUSALS[a.code] ?? 'failed' };
      const saved = savedOf(a.body);
      return saved ? { ok: true, saved } : { ok: false, code: 'failed' };
    },
    async checkBuyerVat(invoiceId) {
      const a = await requestJson(CHECK_PATH, opts, CODES, { invoiceId });
      if (!a.ok) return NO_VERDICT[a.code] ?? 'unavailable';
      const b = a.body;
      // An answer about another invoice, or one that says allowed next to a refusal, is no answer.
      return hasOnly(b, ['invoiceId', 'allowed', 'code']) && b.invoiceId === invoiceId && isOneOf(b.code, VERDICTS) && b.allowed === isPrintable(b.code) ? b.code : 'unavailable';
    },
  };
}

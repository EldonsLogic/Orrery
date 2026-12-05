// Slugs of the resource pages. Plain data so pages.ts (also used by client components) never pulls in the file reader.
export const VENDOR_SLUGS = ['qoyod', 'wafeq', 'zoho-books', 'odoo', 'daftra'] as const;
export const METHOD_SLUGS = ['spreadsheets', 'traditional-erp'] as const;
export const GUIDE_SLUGS = ['zatca-phase-2', 'uae-e-invoicing', 'egypt-e-invoice-and-e-receipt', 'moving-from-spreadsheets'] as const;
export const TERM_SLUGS = [
  'zatca', 'fatoora', 'vat', 'e-invoice', 'e-receipt', 'peppol', 'accredited-service-provider', 'wage-protection-system',
  'mudad', 'end-of-service', 'gosi', 'egyptian-tax-authority', 'pdpl', 'corporate-tax',
] as const;

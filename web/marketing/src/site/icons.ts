// Icon names used by the page map. Icon.tsx must map every name to a lucide-react icon (checked by the compiler).
export const ICON_NAMES = [
  'platform', 'workflow', 'assistant', 'trust', 'pricing',
  'accounting', 'banking', 'payments', 'tax', 'invoice', 'reports',
  'sales', 'purchasing', 'inventory', 'manufacturing', 'pos', 'storefront',
  'hr', 'payroll', 'projects', 'crm', 'inbox', 'email', 'marketing',
  'trading', 'wholesale', 'retail', 'ecommerce', 'contracting', 'cog', 'services',
  'owner', 'finance', 'operations', 'team', 'growth', 'partner',
  'country', 'integrations', 'compare', 'guides', 'glossary', 'tools', 'facts', 'changelog', 'help',
  'about', 'contact', 'press', 'status', 'terms', 'privacy', 'cookies', 'data', 'network', 'rules',
  'modules', 'solutions', 'chevron', 'menu', 'close', 'globe', 'arrow', 'external', 'check',
] as const;
export type IconName = (typeof ICON_NAMES)[number];

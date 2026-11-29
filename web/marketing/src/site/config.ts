// Site-wide constants. One switch controls indexing: while SITE_PUBLIC is false every page is noindex and
// robots.txt disallows all crawlers (the public seshna.com stays the coming-soon page until all modules are built).
// RULE (Eldon, 2026-11-29, a must): keep this false on previews and on seshna-marketing.vercel.app. Indexing is
// reviewed and switched on only as a step of connecting seshna.com to this site (WEB-044); nobody flips it otherwise.
export const SITE_PUBLIC = false;

export const SITE_URL = 'https://seshna.com';
export const SITE_NAME = 'Seshna';
export const CONTACT_EMAIL = 'hello@seshna.com';
export const SOCIAL_HANDLE = '@getseshna';
export const COPYRIGHT_YEAR = 2026;
// Public company profiles for Organization JSON-LD; left empty until the profiles are confirmed.
export const SAME_AS: readonly string[] = [];
// Where "Sign in" leads and where the separate status host lives (separate hosts, see the IA).
export const APP_URL = 'https://app.seshna.com';
export const STATUS_URL = 'https://status.seshna.com';

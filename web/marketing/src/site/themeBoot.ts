/**
 * The no-flash theme boot script, inline in <head>. Its exact text is hashed into the CSP header in vercel.json
 * (Q-97); csp.test.ts fails when this text changes without the hash. Change both together.
 */
export const THEME_BOOT_SCRIPT =
  "try{var t=localStorage.getItem('seshna-theme');if(t==='light'||t==='dark')document.documentElement.setAttribute('data-theme',t)}catch(e){}";

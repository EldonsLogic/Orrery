// Server-rendered HTML shells. No scripts, no cookies, tokens-only CSS, direction from the language.
import { directionOf, t } from './i18n.mjs';

export const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

// The Latin brand name is isolated from the surrounding Arabic (ADR-0066): <bdi> in HTML, first-strong isolates in plain-text titles.
const brandText = (locale) => `\u2068${t(locale, 'brand')}\u2069`;
const brandHtml = (locale) => `<bdi>${esc(t(locale, 'brand'))}</bdi>`;

function shell(locale, title, body, { tone = '' }) {
  const other = locale === 'ar' ? 'en' : 'ar';
  return `<!doctype html>
<html lang="${locale}" dir="${directionOf(locale)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<meta name="referrer" content="same-origin">
<title>${title ? `${esc(title)} - ` : ''}${brandText(locale)}</title>
<link rel="stylesheet" href="/tokens.css" referrerpolicy="no-referrer">
<link rel="stylesheet" href="/tokens.proposed.css" referrerpolicy="no-referrer">
<link rel="stylesheet" href="/public.css" referrerpolicy="no-referrer">
</head>
<body>
<main class="${tone}">
${body}
<p class="lang"><a href="?lang=${other}" hreflang="${other}" lang="${other}">${esc(t(other, 'switchLanguage'))}</a></p>
</main>
</body>
</html>`;
}

/** A confirm page: a plain POST form, so link scanners that only GET never trigger the action. */
export function confirmPage(locale, kind, path, doc = null, proof = null) {
  // doc (accept only): { title, version } as shown to the person; the version is posted back with a confirmation (proof) tying it to this link, so only a revision this page issued is recorded.
  const docBlock = doc ? `\n<p class="doc"><strong>${esc(doc.title)}</strong><br>${esc(t(locale, 'accept.versionLabel'))}: <bdi>${esc(doc.version)}</bdi></p>` : '';
  const hidden = doc ? `<input type="hidden" name="v" value="${esc(doc.version)}"><input type="hidden" name="c" value="${esc(proof)}">` : '';
  const body = `<h1>${esc(t(locale, `${kind}.title`))}</h1>
<p>${esc(t(locale, `${kind}.intro`))}</p>${docBlock}
<form method="post" action="?lang=${locale}">${hidden}<button type="submit">${esc(t(locale, `${kind}.button`))}</button></form>`;
  return shell(locale, t(locale, `${kind}.title`), body, { path });
}

export function donePage(locale, kind, path) {
  const body = `<h1>${esc(t(locale, `${kind}.title`))}</h1>\n<p role="status">${esc(t(locale, `${kind}.done`))}</p>`;
  return shell(locale, t(locale, `${kind}.title`), body, { path, tone: 'ok' });
}

export function storePage(locale, path) {
  const body = `<h1>${esc(t(locale, 'store.title'))}</h1>\n<p>${esc(t(locale, 'store.intro'))}</p>`;
  return shell(locale, t(locale, 'store.title'), body, { path });
}

/** errorKey is a key under errors.* so the message names the problem and the fix in plain words. */
export function errorPage(locale, errorKey, path) {
  const body = `<h1>${brandHtml(locale)}</h1>\n<p role="alert">${esc(t(locale, `errors.${errorKey}`))}</p>`;
  return shell(locale, null, body, { path, tone: 'error' });
}

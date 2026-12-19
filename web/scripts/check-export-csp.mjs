// WEB-053: build-time CSP check for a static export (no report endpoint, #371 N1). Walks every .html in the export,
// finds the enforced Content-Security-Policy that vercel.json sends for that URL, and fails when any executable inline
// script's SHA-256 is not listed in script-src, when script-src allows 'unsafe-inline' or 'unsafe-eval', when a page
// has an inline event handler or javascript: URL, or when a script src is not same-origin.
// Usage: node check-export-csp.mjs <outDir> <vercel.json>
import { createHash } from 'node:crypto';
import { readdirSync, readFileSync, realpathSync, statSync } from 'node:fs';
import { join, relative, resolve, sep } from 'node:path';
import { fileURLToPath, URL } from 'node:url';

const SCRIPT_RE = /<script\b([^>]*)>([\s\S]*?)<\/script\s*>/gi;
// HTML's whitespace only (CR before newline normalisation). JavaScript's \s also matches U+00A0, U+000B and others,
// which a browser reads as ordinary characters.
export const HTML_WS = '\\t\\n\\f\\r ';
// Attribute as HTML tokenises it: name, then an optional double-quoted, single-quoted or unquoted value.
export const ATTR_RE = new RegExp(
  `([^${HTML_WS}/>][^${HTML_WS}/>=]*)(?:[${HTML_WS}]*=[${HTML_WS}]*(?:"([^"]*)"|'([^']*)'|([^${HTML_WS}>]+)))?`,
  'g',
);

export function parseAttrs(raw) {
  const out = new Map();
  for (const m of raw.matchAll(ATTR_RE)) {
    const name = m[1].toLowerCase();
    if (!out.has(name)) out.set(name, m[2] ?? m[3] ?? m[4] ?? ''); // HTML keeps the first duplicate
  }
  return out;
}

/** Attribute names of every start tag. Each `<name` is read on its own, so no earlier quote or comment can hide one. */
function attrNames(html) {
  const sticky = new RegExp(`[${HTML_WS}/]*${ATTR_RE.source}`, 'y');
  const out = [];
  for (const tag of html.matchAll(new RegExp(`<[a-zA-Z][^${HTML_WS}/>]*`, 'g'))) {
    sticky.lastIndex = tag.index + tag[0].length;
    for (let m = sticky.exec(html); m; m = sticky.exec(html)) out.push(m[1]);
  }
  return out;
}

/** True when the text before a script leaves an <svg> element open. There SVG rules apply: `src` is ignored and the
 * element's own text runs. A script under <foreignObject> counts too, which fails closed. */
function insideSvg(before) {
  const markup = before.replace(SCRIPT_RE, '').replace(/<!--[\s\S]*?-->/g, '');
  const opens = (markup.match(/<svg(?=[\s/>])(?:"[^"]*"|'[^']*'|[^'">])*(?<!\/)>/gi) ?? []).length;
  return opens > (markup.match(/<\/svg\s*>/gi) ?? []).length;
}

/** Inline scripts the browser checks against CSP: classic and module scripts, import maps, speculation rules.
 * Data blocks (any other type, e.g. application/ld+json) are never executed and CSP does not apply to them
 * (HTML "prepare the script element": unknown types return before the CSP inline check). Conservative: any type
 * mentioning a JS language counts as executable even if the browser would treat it as a data block. */
export function isExecutableType(attrs) {
  if (!attrs.has('type')) return true;
  const t = attrs.get('type').trim().toLowerCase();
  if (t === '' || t === 'module' || t === 'importmap' || t === 'speculationrules') return true;
  return /javascript|ecmascript|jscript|livescript/.test(t);
}

/** Classic script: what the externalizer may move to a file without changing semantics. */
export function isClassicType(attrs) {
  if (!attrs.has('type')) return true;
  const t = attrs.get('type').trim().toLowerCase();
  return t === '' || /javascript|ecmascript|jscript|livescript/.test(t);
}

/** CSP hashes the script text after the HTML input stream's newline normalisation (CRLF and CR become LF). */
export const cspHash = (text) =>
  `'sha256-${createHash('sha256').update(text.replace(/\r\n?/g, '\n'), 'utf8').digest('base64')}'`;

export function inlineScripts(html) {
  const out = [];
  for (const m of html.matchAll(SCRIPT_RE)) {
    const attrs = parseAttrs(m[1]);
    const svg = insideSvg(html.slice(0, m.index));
    // An empty script is neither run nor checked against CSP.
    if (!m[2] || (attrs.has('src') && !svg)) continue;
    out.push({ index: m.index, length: m[0].length, rawAttrs: m[1], attrs, text: m[2], svg });
  }
  return out;
}

export function parsePolicy(value) {
  const d = new Map();
  for (const part of value.split(';')) {
    const [name, ...sources] = part.trim().split(/\s+/);
    if (name && !d.has(name.toLowerCase())) d.set(name.toLowerCase(), sources);
  }
  return d;
}

/** Vercel `source` patterns used here are plain paths, regex groups and the named-group form `/:name(regex)` (the form
 * Vercel's reference shows for a negative lookahead). Any other named parameter is refused. */
export function sourceMatches(source, urlPath) {
  const plain = source.replace(/:[A-Za-z_]\w*(?=\()/g, '');
  if (/:[A-Za-z_]/.test(plain)) throw new Error(`unsupported vercel source pattern (named param): ${source}`);
  return new RegExp(`^${plain}$`).test(urlPath);
}

/** The enforced CSP for a URL path. Throws if more than one rule sets it (Vercel's precedence would then matter). */
export function policyFor(vercel, urlPath) {
  const found = [];
  for (const rule of vercel.headers ?? []) {
    const csp = rule.headers.filter((h) => h.key.toLowerCase() === 'content-security-policy');
    // A conditional rule applies to some requests only, which a static check cannot decide.
    if (csp.length && (rule.has || rule.missing)) throw new Error(`${rule.source}: a Content-Security-Policy rule has has or missing`);
    if (sourceMatches(rule.source, urlPath)) found.push(...csp.map((h) => h.value));
  }
  if (found.length > 1) throw new Error(`${urlPath}: ${found.length} Content-Security-Policy rules match; keep sources disjoint`);
  return found[0];
}

export function urlPathOf(outDir, file) {
  const rel = relative(outDir, file).split(sep).join('/');
  return rel === 'index.html' ? '/' : rel.endsWith('/index.html') ? `/${rel.slice(0, -'index.html'.length)}` : `/${rel}`;
}

export function htmlFiles(dir) {
  const out = [];
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) out.push(...htmlFiles(p));
    else if (name.endsWith('.html')) out.push(p);
  }
  return out.sort();
}

/** Origins from a comma- or space-separated NEXT_PUBLIC_ASSET_ORIGIN value (a full URL is cut to its origin). */
export function assetOrigins(value) {
  const out = [];
  for (const v of (value ?? '').split(/[\s,]+/).filter(Boolean)) {
    try {
      out.push(new URL(v).origin);
    } catch {
      out.push(v);
    }
  }
  return out;
}

/** Problems for one page. Pure: tests call it directly. */
export function checkPage(html, policy, where = 'page', imgOrigins = []) {
  const problems = [];
  if (!policy) return [`${where}: no enforced Content-Security-Policy header`];
  const d = parsePolicy(policy);
  const scriptSrc = d.get('script-src') ?? d.get('default-src');
  if (!scriptSrc) return [`${where}: CSP has neither script-src nor default-src`];
  // Allow-list: 'self', 'none' and sha256 hashes only; script-src-elem and script-src-attr override script-src.
  for (const s of scriptSrc) {
    if (!/^('self'|'none'|'sha256-[A-Za-z0-9+/]+={0,2}')$/.test(s)) problems.push(`${where}: script-src allows ${s}`);
  }
  for (const n of ['script-src-elem', 'script-src-attr'])
    if (d.has(n)) problems.push(`${where}: CSP sets ${n}, which overrides script-src; remove it`);
  if (imgOrigins.length) {
    const img = d.get('img-src') ?? d.get('default-src') ?? [];
    for (const o of imgOrigins) if (!img.includes(o)) problems.push(`${where}: img-src lacks asset origin ${o}`);
  }
  const allowed = new Set(scriptSrc.filter((s) => s.startsWith("'sha256-")));

  // Every <script open tag must be one the scanner understood, or a script could hide from it.
  const opens = (html.match(/<script\b/gi) ?? []).length;
  const matched = [...html.matchAll(SCRIPT_RE)].length;
  if (opens !== matched) problems.push(`${where}: ${opens} <script> tags but ${matched} parsed; cannot verify`);

  for (const s of inlineScripts(html)) {
    if (!isExecutableType(s.attrs)) continue;
    const h = cspHash(s.text);
    if (!allowed.has(h)) problems.push(`${where}: inline script ${h}${s.svg ? ' inside <svg>' : ''} not in script-src (starts ${JSON.stringify(s.text.slice(0, 60))})`);
  }
  for (const m of html.matchAll(SCRIPT_RE)) {
    const attrs = parseAttrs(m[1]);
    // An SVG script loads by href or xlink:href.
    for (const name of insideSvg(html.slice(0, m.index)) ? ['src', 'href', 'xlink:href'] : ['src']) {
      const url = attrs.get(name);
      // URL parsing drops tab and newlines and reads a backslash as a slash.
      if (url !== undefined && !/^\/(?![\\/])/.test(url.replace(/[\t\n\r]/g, ''))) problems.push(`${where}: script ${name} is not same-origin: ${url}`);
    }
  }
  // Inline handlers and javascript: URLs need 'unsafe-inline' or 'unsafe-hashes', which we never allow.
  const outside = html.replace(SCRIPT_RE, '<script$1></script>'); // keeps the script tag's own attributes
  for (const n of attrNames(outside)) if (/^on[a-z]/i.test(n)) problems.push(`${where}: inline event handler ${n}`);
  if (/(?:href|src|action|formaction)\s*=\s*["']?\s*javascript:/i.test(outside)) problems.push(`${where}: javascript: URL`);
  return problems;
}

export function checkExport(outDir, vercelPath) {
  const vercel = JSON.parse(readFileSync(vercelPath, 'utf8'));
  const files = htmlFiles(outDir);
  const problems = [];
  const imgOrigins = assetOrigins(process.env.NEXT_PUBLIC_ASSET_ORIGIN);
  for (const f of files) {
    const url = urlPathOf(outDir, f);
    problems.push(...checkPage(readFileSync(f, 'utf8'), policyFor(vercel, url), url, imgOrigins));
  }
  return { files: files.length, problems };
}

if (process.argv[1] && realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const [outDir, vercelPath] = process.argv.slice(2).map((p) => resolve(p));
  if (!outDir || !vercelPath) {
    console.error('usage: check-export-csp.mjs <outDir> <vercel.json>');
    process.exit(2);
  }
  const { files, problems } = checkExport(outDir, vercelPath);
  if (files === 0) {
    console.error(`check-export-csp: no .html files in ${outDir}`);
    process.exit(1);
  }
  if (problems.length) {
    console.error(problems.slice(0, 50).join('\n'));
    console.error(`check-export-csp: ${problems.length} problem(s) in ${files} pages`);
    process.exit(1);
  }
  console.log(`check-export-csp: ${files} pages, every executable inline script is hashed in the enforced script-src`);
}

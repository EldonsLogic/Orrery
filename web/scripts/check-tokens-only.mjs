// Rejects colour literals, font-family literals and physical-direction CSS in web sources
// (ADR-0022, AGENTS.md "tokens only"). Token files are exempt.
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const EXEMPT = /(^|\/)tokens(\.proposed)?(\.generated)?\.css$/;
// The @font-face file names the families once; every other font-family stays token-only.
const FACE_FILE = /(^|\/)app\/src\/styles\/fonts\.css$/;
const EXT = /\.(css|ts|tsx)$/;
const SKIP_DIRS = new Set(['node_modules', '.next', 'out', 'theme']);

// CSS named colours (CSS Color 4). `transparent` and `currentcolor` are keywords, not palette colours, and stay allowed.
const NAMED = 'aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue blueviolet brown burlywood cadetblue chartreuse chocolate coral cornflowerblue cornsilk crimson cyan darkblue darkcyan darkgoldenrod darkgray darkgreen darkgrey darkkhaki darkmagenta darkolivegreen darkorange darkorchid darkred darksalmon darkseagreen darkslateblue darkslategray darkslategrey darkturquoise darkviolet deeppink deepskyblue dimgray dimgrey dodgerblue firebrick floralwhite forestgreen fuchsia gainsboro ghostwhite gold goldenrod gray green greenyellow grey honeydew hotpink indianred indigo ivory khaki lavender lavenderblush lawngreen lemonchiffon lightblue lightcoral lightcyan lightgoldenrodyellow lightgray lightgreen lightgrey lightpink lightsalmon lightseagreen lightskyblue lightslategray lightslategrey lightsteelblue lightyellow lime limegreen linen magenta maroon mediumaquamarine mediumblue mediumorchid mediumpurple mediumseagreen mediumslateblue mediumspringgreen mediumturquoise mediumvioletred midnightblue mintcream mistyrose moccasin navajowhite navy oldlace olive olivedrab orange orangered orchid palegoldenrod palegreen paleturquoise palevioletred papayawhip peachpuff peru pink plum powderblue purple rebeccapurple red rosybrown royalblue saddlebrown salmon sandybrown seagreen seashell sienna silver skyblue slateblue slategray slategrey snow springgreen steelblue tan teal thistle tomato turquoise violet wheat white whitesmoke yellow yellowgreen';
// Only colour-bearing properties are inspected, so ordinary words in code ("red" as a variable) are not flagged.
// Written with optional hyphens and matched case-insensitively, so each entry covers the CSS and the camelCase JS form
// (column-rule-color and columnRuleColor, -webkit-text-fill-color and WebkitTextFillColor).
const COLOUR_PROP = [
  'color', 'background(?:-?(?:color|image))?', 'border(?:-?(?:top|bottom|left|right|inline|block)(?:-?(?:start|end))?)?(?:-?color)?',
  'border-?image(?:-?source)?', 'outline(?:-?color)?', 'column-?rule(?:-?color)?', 'scrollbar-?color', 'stop-?color', 'flood-?color',
  'lighting-?color', 'fill', 'stroke', 'box-?shadow', 'text-?shadow', 'text-?decoration(?:-?color)?', 'text-?emphasis(?:-?color)?',
  '-?webkit-?text-?fill-?color', '-?webkit-?text-?stroke(?:-?color)?', 'caret-?color', 'accent-?color', 'filter', 'backdrop-?filter',
  '-?(?:webkit-?)?mask(?:-?image)?',
].join('|');
const NAMED_ALT = NAMED.split(' ').join('|');
// A declaration start: property, optional closing quote of a JS key, colon. The value is read by valueEnd below.
const DECL_RE = new RegExp(`(?:^|[\\s;{"'\`,])(?:${COLOUR_PROP})["']?\\s*:`, 'gi');
// A colour word inside a value; a property access (colors.red), a custom property (--red-ish) or $red is not a literal.
const WORD_RE = new RegExp(`(?<![\\w.$-])(?:${NAMED_ALT})(?![\\w$-])`, 'gi');
// SVG / JSX / HTML colour attributes whose whole value is a named colour: fill="red", stopColor={'white'}.
// Needs whitespace before the name and skips `const color = "red"` declarations.
const ATTR_RE = new RegExp(`(?<=\\s)(?<!\\b(?:const|let|var)\\s+)(?:fill|stroke|stop-?color|flood-?color|lighting-?color|color)\\s*=\\s*(?:\\{\\s*)?(["'\`])\\s*(${NAMED_ALT})\\s*\\1`, 'gid');
// A file name such as url(red.png) is not a colour; blank url(...) contents, keeping newlines so offsets and lines stay true.
const stripUrls = (text) => text.replace(/url\([^)]*\)/gi, (m) => m.replace(/[^\n]/g, ' '));
// The next line starts a new key (`label: ...`), a comment, or is blank.
const NEXT_STOP = /^[ \t]*(?:["']?[A-Za-z_$-][\w$-]*["']?[ \t]*:|\/\/|\/\*|\*|$)/;

// A value ends at ; { or }. A `${` interpolation is read through to its closing brace, and so is a nested JS object:
// a `{` that opens the value or follows ( ? : , [ & | in it (call argument, ternary branch). In .css files nothing else ends it, and comments are stepped over. Elsewhere it continues onto
// the next line only while the value so far is empty or ends in : , or ( (multi-line box-shadow, gradients, a JS value
// on the next line), and never into a line that starts a key or comment.
function valueEnd(text, start, css) {
  const open = []; // one entry per unclosed brace: true when it is a nested object
  for (let i = start; i < text.length; i++) {
    const c = text[i];
    if (css && c === '/' && text[i + 1] === '*') {
      const close = text.indexOf('*/', i + 2);
      i = close < 0 ? text.length : close + 1;
    } else if (c === '{') {
      const interpolation = text[i - 1] === '$';
      const before = text.slice(start, i).trimEnd();
      if (!interpolation && !open.length && before && (css || !/[(?:,[&|]$/.test(before))) return i;
      open.push(!interpolation);
    } else if (c === '}') {
      if (!open.length) return i;
      if (open.pop() && !open.length) return i;
    } else if (open.length) continue;
    else if (c === ';') return i;
    else if (c === '\n' && !css) {
      const sofar = text.slice(start, i).trimEnd();
      if (sofar && !/[:,(]$/.test(sofar)) return i;
      const next = text.slice(i + 1, (text.indexOf('\n', i + 1) + 1 || text.length + 1) - 1);
      if (NEXT_STOP.test(next)) return i;
    }
  }
  return text.length;
}

// A comment that reads like a declaration keeps the line-based rule, so its prose is not read on as a CSS value.
const inComment = (text, i) => text.lastIndexOf('/*', i) > text.lastIndexOf('*/', i);

// Named colours, scanned over the whole text so values that span lines are caught. Reports the line where each
// colour word appears (not the declaration start), once per line. Comments and string literals are scanned like code
// (fail closed): a comment that reads like a declaration with a named colour is flagged; rephrase it.
function scanNamed(text, css) {
  const src = stripUrls(text);
  const starts = [0];
  for (let i = 0; i < src.length; i++) if (src[i] === '\n') starts.push(i + 1);
  const lineOf = (idx) => { let lo = 0, hi = starts.length - 1; while (lo < hi) { const m = (lo + hi + 1) >> 1; if (starts[m] <= idx) lo = m; else hi = m - 1; } return lo + 1; };
  const lines = new Set();
  for (const d of src.matchAll(DECL_RE)) {
    const from = d.index + d[0].length;
    const value = src.slice(from, valueEnd(src, from, css && !inComment(src, from)));
    for (const w of value.matchAll(WORD_RE)) lines.add(lineOf(from + w.index));
  }
  for (const a of src.matchAll(ATTR_RE)) lines.add(lineOf(a.indices[2][0]));
  return [...lines];
}

const NAMED_MSG = 'CSS named colour; use a var(--color-*) token';
const RULES = [
  { id: 'colour-hex', re: /#[0-9a-fA-F]{3,8}\b/, msg: 'hex colour literal; use a var(--color-*) token' },
  { id: 'colour-fn', re: /\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(/i, msg: 'colour function literal; use a var(--color-*) token' },
  { id: 'font-family', re: /font-family\s*:(?!\s*var\()/i, msg: 'font-family literal; use var(--font-*)' },
  { id: 'font-family-js', re: /\bfontFamily\s*:(?!\s*['"`]?var\()/, msg: 'fontFamily literal; use var(--font-*)' },
  { id: 'physical-prop', re: /(?:^|[\s;{"'`])(?:margin|padding|border)-(?:left|right)(?:-[a-z]+)?\s*:/i, msg: 'physical property; use logical (inline-start/end)' },
  { id: 'physical-radius', re: /border-(?:top|bottom)-(?:left|right)-radius\s*:/i, msg: 'physical radius; use start-start/end-end etc.' },
  { id: 'physical-offset', re: /(?:^|[\s;{"'`])(?:left|right)\s*:/i, msg: 'physical offset; use inset-inline-start/end' },
  { id: 'physical-align', re: /(?:text-align|float|clear)\s*:\s*(?:left|right)\b/i, msg: 'physical alignment; use start/end' },
  { id: 'physical-js', re: /\b(?:margin|padding|border)(?:Left|Right)\b|\btextAlign\s*:\s*['"](?:left|right)['"]/, msg: 'physical style key; use logical properties' },
];

export function scanText(text, file = '<memory>') {
  const out = [];
  if (EXEMPT.test(file.replaceAll('\\', '/'))) return out;
  for (const line of scanNamed(text, file.endsWith('.css'))) out.push({ file, line, rule: 'colour-named', msg: NAMED_MSG });
  text.split('\n').forEach((line, i) => {
    for (const r of RULES) if (!(r.id === 'font-family' && FACE_FILE.test(file.replaceAll('\\', '/'))) && r.re.test(line)) out.push({ file, line: i + 1, rule: r.id, msg: r.msg });
  });
  return out.sort((a, b) => a.line - b.line);
}

function* walk(dir) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) {
      if (!SKIP_DIRS.has(name)) yield* walk(p);
    } else if (EXT.test(name)) yield p;
  }
}

export function scanDirs(dirs) {
  return dirs.flatMap((d) => [...walk(d)].flatMap((f) => scanText(readFileSync(f, 'utf8'), f)));
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
  const found = scanDirs(['app/src', 'marketing/src'].map((d) => join(root, d)));
  for (const f of found) console.error(`${relative(root, f.file)}:${f.line} [${f.rule}] ${f.msg}`);
  if (found.length) process.exit(1);
  console.log('check-tokens-only: ok');
}

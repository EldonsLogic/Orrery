import test from 'node:test';
import assert from 'node:assert/strict';
import { scanText } from './check-tokens-only.mjs';

const rules = (t, f) => scanText(t, f).map((x) => x.rule);

test('clean token CSS passes', () => {
  assert.deepEqual(rules('.a { color: var(--color-text); margin-inline-start: 8px; text-align: start; font-family: var(--font-body); }'), []);
});
test('rejects hex and colour functions', () => {
  assert.deepEqual(rules('.a { color: #fff; }'), ['colour-hex']);
  assert.deepEqual(rules('.a { background: rgb(0 0 0); }'), ['colour-fn']);
  assert.deepEqual(rules('const c = "hsl(10 10% 10%)";'), ['colour-fn']);
});
test('rejects font-family literals but allows var()', () => {
  assert.deepEqual(rules('.a { font-family: Arial, sans-serif; }'), ['font-family']);
  assert.deepEqual(rules('const s = { fontFamily: "Arial" };'), ['font-family-js']);
  assert.deepEqual(rules('const s = { fontFamily: "var(--font-body)" };'), []);
});
test('rejects physical direction properties', () => {
  assert.deepEqual(rules('.a { margin-left: 4px; }'), ['physical-prop']);
  assert.deepEqual(rules('.a { padding-right: 4px; }'), ['physical-prop']);
  assert.deepEqual(rules('.a { left: 0; }'), ['physical-offset']);
  assert.deepEqual(rules('.a { text-align: right; }'), ['physical-align']);
  assert.deepEqual(rules('.a { border-top-left-radius: 4px; }'), ['physical-radius']);
  assert.deepEqual(rules('const s = { marginLeft: 4 };'), ['physical-js']);
});
test('token files are exempt', () => {
  assert.deepEqual(rules('a{color:#fff}', 'web/app/src/styles/tokens.generated.css'), []);
  assert.deepEqual(rules('a{color:#fff}', 'web/app/src/styles/tokens.proposed.generated.css'), []);
  assert.deepEqual(rules('a{color:#fff}', 'docs/brand/tokens/tokens.css'), []);
});
test('logical properties are not flagged', () => {
  assert.deepEqual(rules('.a { inset-inline-start: 0; border-inline-end: 1px solid var(--color-text); }'), []);
});
test('rejects CSS named colours in colour properties (Q-120)', () => {
  assert.deepEqual(rules('.a { color: red; }'), ['colour-named']);
  assert.deepEqual(rules('.a { background: White; }'), ['colour-named']);
  assert.deepEqual(rules('.a { border: 1px solid rebeccapurple; }'), ['colour-named']);
  assert.deepEqual(rules('.a { box-shadow: 0 0 4px black; }'), ['colour-named']);
  assert.deepEqual(rules('.a { fill: navy; stroke: gold }'), ['colour-named']);
  assert.deepEqual(rules('const s = { backgroundColor: "tomato" };'), ['colour-named']);
  assert.deepEqual(rules('const s = { color: "red" };'), ['colour-named']);
});
test('rejects named colours inside var() fallbacks, color-mix() and gradients', () => {
  assert.deepEqual(rules('.a { color: var(--missing, red); }'), ['colour-named']);
  assert.deepEqual(rules('.a { background: color-mix(in srgb, red 50%, blue); }'), ['colour-named']);
  assert.deepEqual(rules('.a { background: linear-gradient(red, blue); }'), ['colour-named']);
});
test('named-colour rule has no false positives on tokens, keywords or ordinary code', () => {
  assert.deepEqual(rules('.a { color: var(--color-text); background: transparent; border-color: currentColor; fill: none; }'), []);
  assert.deepEqual(rules('.a { color: var(--red-ish); border: 1px solid var(--color-border); }'), []);
  assert.deepEqual(rules('.a { background-image: url(red.png); }'), []);
  assert.deepEqual(rules('const red = 1; const label = "red flag";'), []);
  assert.deepEqual(rules('.a { content: "color: red"; }').length, 1); // a literal string that still looks like a declaration is flagged: fail closed
});
test('the @font-face file may name families, nothing else may', () => {
  assert.deepEqual(rules('@font-face { font-family: "Cairo"; }', 'app/src/styles/fonts.css'), []);
  assert.deepEqual(rules('@font-face { font-family: "Cairo"; }', 'app/src/styles/other.css'), ['font-family']);
  assert.deepEqual(rules('@font-face { color: #fff; }', 'app/src/styles/fonts.css'), ['colour-hex']);
  assert.deepEqual(rules('@font-face { font-family: "Cairo"; }', 'marketing/src/styles/fonts.css'), ['font-family']);
  assert.deepEqual(rules('@font-face { font-family: "Cairo"; }', 'app/src/components/styles/fonts.css'), ['font-family']);
  assert.deepEqual(rules('@font-face { font-family: "Cairo"; }', '/repo/web/app/src/styles/fonts.css'), []);
});

// WEB-053: wider named-colour coverage.
const named = (t) => scanText(t).filter((x) => x.rule === 'colour-named').map((x) => x.line);
test('rejects named colours in more colour-bearing CSS properties and their camelCase forms', () => {
  for (const decl of [
    'column-rule: 1px solid red', 'column-rule-color: red', 'scrollbar-color: red blue', 'stop-color: white',
    'flood-color: black', 'lighting-color: white', 'border-block-start-color: red', 'border-inline-end: 1px solid red',
    'border-block: 1px solid red', 'outline: 2px solid navy', 'background-image: linear-gradient(red, blue)',
    'background: radial-gradient(circle, white, black)', 'text-emphasis: filled red', 'text-emphasis-color: red',
    '-webkit-text-fill-color: white', '-webkit-text-stroke: 1px black', '-webkit-text-stroke-color: black',
    'filter: drop-shadow(0 0 2px black)', 'mask: linear-gradient(black, transparent)',
  ]) assert.deepEqual(named(`.a { ${decl}; }`), [1], decl);
  for (const decl of [
    'columnRuleColor: "red"', 'scrollbarColor: "red blue"', 'stopColor: "white"', 'floodColor: "black"',
    'lightingColor: "white"', 'borderInlineEndColor: "red"', 'borderBlock: "1px solid red"', 'outline: "1px solid red"',
    'backgroundImage: "linear-gradient(red, blue)"', 'textEmphasisColor: "red"', 'WebkitTextFillColor: "white"',
    'WebkitTextStrokeColor: "black"', 'filter: "drop-shadow(0 0 2px black)"',
  ]) assert.deepEqual(named(`const s = { ${decl} };`), [1], decl);
});
test('keywords stay allowed in the new properties', () => {
  assert.deepEqual(named('.a { scrollbar-color: transparent currentcolor; outline: none; stop-color: inherit; column-rule-color: initial; text-emphasis-color: unset; }'), []);
});
test('rejects named colours in SVG and JSX colour attributes', () => {
  for (const el of [
    '<path fill="red" />', "<path stroke='navy' />", '<stop stopColor="white" />', '<stop stop-color="white" />',
    '<feFlood floodColor="black" />', '<feDiffuseLighting lightingColor="white" />', '<font color="red">',
    "<path fill={'red'} />", '<path fill={"red"} />', '<path fill={`red`} />',
  ]) assert.deepEqual(named(el), [1], el);
});
test('colour attributes with tokens or keywords pass', () => {
  assert.deepEqual(named('<path fill="none" stroke="currentColor" />'), []);
  assert.deepEqual(named('<path fill="var(--color-text)" stroke={tone} />'), []);
  assert.deepEqual(named('<stop stopColor="transparent" />'), []);
  assert.deepEqual(named('const color = "red";'), []);
});
test('multi-line values are caught on the line of the colour word', () => {
  assert.deepEqual(named('.a {\n  box-shadow:\n    0 0 0 1px var(--color-a),\n    0 0 4px red;\n}'), [4]);
  assert.deepEqual(named('const s = {\n  color:\n    "white",\n};'), [3]);
  assert.deepEqual(named('.a {\n  background: linear-gradient(\n    to bottom,\n    white,\n    black\n  );\n}'), [4, 5]);
});
test('multi-line scanning does not run into following code', () => {
  assert.deepEqual(named('const s = {\n  color: theme.text,\n  label: "red flag",\n};'), []);
  assert.deepEqual(named('const s = { color: tone }\nconst label = "red";'), []);
  assert.deepEqual(named('.a {\n  color: var(--color-text)\n}\n/* red */'), []);
  assert.deepEqual(named('const c = {\n  color: colors.red,\n};'), []);
  assert.deepEqual(named('.a {\n  background:\n    url(red.png),\n    var(--color-bg);\n}'), []);
  assert.deepEqual(named('const pick = (fill: string) => (ratio(WHITE, fill) >= 4.5 ? WHITE : DARK);'), []);
});

test('L6: named colours inside ${...} and nested objects are caught', () => {
  assert.deepEqual(named('const s = `color: ${on ? "red" : "blue"};`;'), [1]);
  assert.deepEqual(named('const s = `border: 1px solid ${on ? "red" : x};`;'), [1]);
  assert.deepEqual(named('const s = { color: {light: "white"} };'), [1]);
  assert.deepEqual(named('const s = {\n  color: {\n    light: { a: "var(--color-a)" },\n    dark: "navy",\n  },\n};'), [4]);
  assert.deepEqual(named('const s = `color: ${theme.red};`;'), []);
  assert.deepEqual(named('const s = { color: {light: theme.text} };\nconst label = "red";'), []);
});

test('L7: in .css files a value ends only at ; { or }', () => {
  const lines = (css) => scanText(css, 'a.css').filter((f) => f.rule === 'colour-named').map((f) => f.line);
  assert.deepEqual(lines('.a {\n  box-shadow: 0 0 0 1px\n    red;\n}'), [3]);
  assert.deepEqual(lines('.a {\n  box-shadow:\n    /* ring; soft */\n    0 0 0 1px red;\n}'), [4]);
  assert.deepEqual(lines('.a {\n  color: var(--color-text)\n}\n/* red */'), []);
  assert.deepEqual(lines('/* Border: 1px.\n * checked against white backdrops */'), []);
  assert.deepEqual(lines('.a {\n  background:\n    url(red.png),\n    var(--color-bg);\n}'), []);
});

test('L2: a nested object after a call or a ternary is read', () => {
  assert.deepEqual(named('const s = { color: fn({ a: "red" }) };'), [1]);
  assert.deepEqual(named('const s = { color: on ? { a: "red" } : x };'), [1]);
  assert.deepEqual(named('const s = { color: on ? x : { a: "red" } };'), [1]);
  assert.deepEqual(named('function f(color: string) {\n  return "red";\n}'), []);
});

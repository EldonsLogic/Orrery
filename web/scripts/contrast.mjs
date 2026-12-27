// WCAG 2.x contrast of two #RRGGBB colours, and one colour laid over another. Pure, so a service can use it too.
// https://www.w3.org/TR/WCAG22/#contrast-minimum (accessed 2026-11-21)
const rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
export const mix = (fg, a, bg) => { // fg at alpha a over bg, hex out
  const f = rgb(fg), b = rgb(bg);
  return `#${f.map((c, i) => Math.round(c * a + b[i] * (1 - a)).toString(16).padStart(2, '0')).join('')}`;
};
const lum = (h) => {
  const [r, g, b] = rgb(h).map((c) => { const x = c / 255; return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
export const ratio = (a, b) => {
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
};

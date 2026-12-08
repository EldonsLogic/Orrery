// Geometry for the hero cards' dotted drawings: pure functions, no React. Canvas pixels in, dots and flows out.
export type ArtKind = 'mark' | 'setup' | 'daily' | 'trust';
export type P = [number, number];
export type Dot = { x: number; y: number; a: number; r: number; phase: number };
export type Flow = { pts: P[]; count: number; speed: number; offset: number };

/** Evenly spaced points along a polyline. */
function sample(points: P[], gap: number): P[] {
  const out: P[] = [];
  let carry = 0;
  for (let i = 1; i < points.length; i++) {
    const [x1, y1] = points[i - 1], [x2, y2] = points[i];
    const length = Math.hypot(x2 - x1, y2 - y1);
    let d = carry;
    for (; d < length; d += gap) out.push([x1 + (x2 - x1) * d / length, y1 + (y2 - y1) * d / length]);
    carry = d - length;
  }
  return out;
}
const circle = (cx: number, cy: number, r: number, from = 0, to = Math.PI * 2): P[] =>
  Array.from({ length: 97 }, (_, i) => { const a = from + (to - from) * i / 96; return [cx + Math.cos(a) * r, cy + Math.sin(a) * r]; });
function roundRect(x: number, y: number, w: number, h: number, r: number): P[] {
  const corner = (cx: number, cy: number, start: number) => Array.from({ length: 7 }, (_, i) => { const a = start + Math.PI / 2 * i / 6; return [cx + Math.cos(a) * r, cy + Math.sin(a) * r] as P; });
  const pts = [...corner(x + w - r, y + r, -Math.PI / 2), ...corner(x + w - r, y + h - r, 0), ...corner(x + r, y + h - r, Math.PI / 2), ...corner(x + r, y + r, Math.PI)];
  return [...pts, pts[0]];
}
const pathLength = (pts: P[]) => pts.reduce((sum, p, i) => i ? sum + Math.hypot(p[0] - pts[i - 1][0], p[1] - pts[i - 1][1]) : 0, 0);
export function pointAt(pts: P[], t: number): P {
  let target = t * pathLength(pts);
  for (let i = 1; i < pts.length; i++) {
    const seg = Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
    if (target <= seg) { const k = seg ? target / seg : 0; return [pts[i - 1][0] + (pts[i][0] - pts[i - 1][0]) * k, pts[i - 1][1] + (pts[i][1] - pts[i - 1][1]) * k]; }
    target -= seg;
  }
  return pts[pts.length - 1];
}

/** The drawing for each slide, in canvas pixels. Outlines are dotted; centerpieces are DOM. */
export function build(kind: ArtKind, w: number, h: number, cx: number, cy: number, s: number, mark: Path2D | null, ctx: CanvasRenderingContext2D) {
  const dots: Dot[] = [], flows: Flow[] = [];
  const gap = Math.max(5, s / 85);
  const add = (pts: P[], a: number, r = 1, step = gap) => sample(pts, step).forEach(([x, y]) => dots.push({ x, y, a, r, phase: (x + y) * .018 }));
  const lineAcross = (y: number, a: number) => add([[0, y], [w, y]], a, .9, gap * 1.4);
  if (kind === 'mark') {
    lineAcross(cy, .2); add([[cx, 0], [cx, h]], .2, .9, gap * 1.4);
    add(circle(cx, cy, s * .5), .3); add(circle(cx, cy, s * .33), .18, .9);
    add([[cx - s * .5, cy - s * .5], [cx + s * .5, cy + s * .5]], .12, .9, gap * 1.3);
    add([[cx + s * .5, cy - s * .5], [cx - s * .5, cy + s * .5]], .12, .9, gap * 1.3);
    if (mark) {
      const size = s * .74, ox = cx - size / 2, oy = cy - size / 2, step = Math.max(3.4, s / 120);
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      for (let y = oy; y < oy + size; y += step) for (let x = ox; x < ox + size; x += step)
        if (ctx.isPointInPath(mark, (x - ox) / size * 256, (y - oy) / size * 256)) dots.push({ x, y, a: w < 700 ? .3 : .44, r: 1.3, phase: (x * .9 + y) * .02 });
    }
    flows.push({ pts: circle(cx, cy, s * .5), count: 3, speed: .035, offset: 0 }, { pts: circle(cx, cy, s * .33, Math.PI * 2, 0), count: 2, speed: .05, offset: .3 });
  } else if (kind === 'setup') {
    // A blueprint: the request in the middle, modules above and below, joined by dotted links.
    for (let x = cx - s * .7; x <= cx + s * .7; x += s * .1) for (let y = cy - s * .5; y <= cy + s * .5; y += s * .1) dots.push({ x, y, a: .14, r: .9, phase: (x + y) * .02 });
    const tw = s * .27, th = s * .17;
    for (const row of [-1, 1]) for (const col of [-1, 0, 1]) {
      const x = cx + col * s * .36, y = cy + row * s * .32;
      add(roundRect(x - tw / 2, y - th / 2, tw, th, s * .03), .55);
      add([[x - tw * .3, y], [x + tw * .3, y]], .3, .9);
      const from: P = [cx + col * s * .12, cy + row * s * .1], to: P = [x, y - row * th / 2];
      const link: P[] = [from, [from[0], (from[1] + to[1]) / 2], [to[0], (from[1] + to[1]) / 2], to];
      add(link, .28, .9);
      flows.push({ pts: link, count: 1, speed: .22 + Math.abs(col) * .04, offset: (col + 1) * .21 + (row + 1) * .13 });
    }
  } else if (kind === 'daily') {
    // A dotted screen with charts; data streams in from both sides to one picture.
    const mw = s * .82, mh = s * .54, top = cy - mh / 2 - s * .04;
    // Streams stay short on the side where the copy sits (only when copy and art share a row).
    const copySide = cx > w * .6 ? -1 : cx < w * .4 ? 1 : 0;
    add(roundRect(cx - mw / 2, top, mw, mh, s * .035), .6);
    add([[cx, top + mh], [cx, top + mh + s * .1]], .45); add([[cx - s * .16, top + mh + s * .1], [cx + s * .16, top + mh + s * .1]], .45);
    [.35, .55, .42, .7, .5, .85].forEach((v, i) => { const x = cx - mw * .4 + i * mw * .07; add([[x, top + mh - s * .05], [x, top + mh - s * .05 - v * mh * .32]], .38, 1, gap * .8); });
    add([[cx + mw * .05, top + mh * .72], [cx + mw * .16, top + mh * .62], [cx + mw * .27, top + mh * .68], [cx + mw * .4, top + mh * .5]], .38);
    for (const side of [-1, 1]) for (let k = 0; k < 7; k++) {
      const y = top + mh * (.12 + k * .13), edge = cx + side * mw / 2, far = edge + side * s * (side === copySide ? .16 : .3);
      const pts: P[] = [[far, y + (k - 3) * s * .04], [edge + side * s * .05, y]];
      add(pts, .1, .8, gap * 1.6);
      flows.push({ pts, count: 2, speed: .16 + (k % 3) * .04, offset: k * .17 + (side + 1) * .08 });
    }
  } else {
    // A dotted document on an approval orbit: draft, review, approve, audit.
    const dw = s * .4, dh = s * .52;
    add(roundRect(cx - dw / 2, cy - dh / 2, dw, dh, s * .03), .6);
    [-.32, -.22, .26, .34].forEach((k, i) => add([[cx - dw * .36, cy + dh * k], [cx + dw * (i % 2 ? .1 : .36), cy + dh * k]], .3, .9));
    const orbit = circle(cx, cy, s * .42, -Math.PI / 2, Math.PI * 1.5);
    add(orbit, .22, .9);
    for (let i = 0; i < 4; i++) { const a = -Math.PI / 2 + i * Math.PI / 2; add(circle(cx + Math.cos(a) * s * .42, cy + Math.sin(a) * s * .42, s * .045), .6); }
    flows.push({ pts: orbit, count: 2, speed: .05, offset: 0 });
  }
  return { dots, flows };
}

/** Where the big line and the notes on it go. Everything here is arithmetic, so it can be tested without a browser. */

export interface Point {
  x: number;
  y: number;
}
export interface Box {
  left: number;
  top: number;
  right: number;
  bottom: number;
}
export interface Size {
  width: number;
  height: number;
}

const CLEAR = 30; // Pixels kept free between the line and the words.
const TOP = 44;
/** Zero sits this far above the bottom edge, so a stock near nothing can still be circled. */
export const FLOOR = 34;

/** The line every few pixels, so a check cannot miss the stretch between two days. */
export function trace(points: Point[], every = 6): Point[] {
  return points.flatMap((point, i) => {
    const next = points[i + 1];
    if (!next) return [point];
    const steps = Math.max(1, Math.ceil(Math.hypot(next.x - point.x, next.y - point.y) / every));
    return Array.from({ length: steps }, (_, n) => ({
      x: point.x + ((next.x - point.x) * n) / steps,
      y: point.y + ((next.y - point.y) * n) / steps,
    }));
  });
}

/** Pixels per dollar: as tall as the line can be without touching the words. It always starts from zero. */
export function fit(values: Point[], words: Box, { height }: Size, floor = FLOOR): number {
  return trace(values).reduce((least, { x, y: value }) => {
    const under = x > words.left - CLEAR && x < words.right + CLEAR;
    return value > 0
      ? Math.min(least, (height - floor - (under ? words.bottom + CLEAR : TOP)) / value)
      : least;
  }, Number.POSITIVE_INFINITY);
}

const touches = (box: Box, { x, y }: Point, by = 0) =>
  x > box.left - by && x < box.right + by && y > box.top - by && y < box.bottom + by;
/** Whether two straight lines cross, or an arrow runs through a box. */
const side = (a: Point, b: Point, c: Point) =>
  Math.sign((b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x));
export const cross = (a: Arrow, b: Arrow) =>
  side(a.from, a.to, b.from) !== side(a.from, a.to, b.to) &&
  side(b.from, b.to, a.from) !== side(b.from, b.to, a.to);
const overlaps = (a: Box, b: Box, by: number) =>
  a.left < b.right + by && a.right > b.left - by && a.top < b.bottom + by && a.bottom > b.top - by;

export interface Arrow {
  from: Point;
  to: Point;
}
export interface Placed extends Box, Arrow {}

/** Up and to the right first, then the other directions, straight below last. */
const ABOVE = [-50, -25, 0, -130, -155, 180, -90, 40, 140, 90];
const BELOW = [75, 105, 90, 50, 130, 25, 155];

/** The nearest free spot for a note around the point it is about, or nothing if there is none. */
export function place(
  target: Point,
  note: Size,
  line: Point[],
  avoid: Box[],
  size: Size,
  { ring = 0, below = false, arrows = [] }: { ring?: number; below?: boolean; arrows?: Arrow[] } = {},
): Placed | undefined {
  for (const reach of [46, 70, 100, 140, 190])
    for (const degrees of below ? BELOW : ABOVE) {
      const [dx, dy] = [Math.cos((degrees * Math.PI) / 180), Math.sin((degrees * Math.PI) / 180)];
      const x = target.x + dx * (reach + note.width / 2);
      const y = target.y + dy * (reach + note.height / 2);
      const box = {
        left: x - note.width / 2,
        right: x + note.width / 2,
        top: y - note.height / 2,
        bottom: y + note.height / 2,
      };
      if (box.left < 12 || box.top < 12 || box.right > size.width - 12 || box.bottom > size.height - 12)
        continue;
      if (avoid.some((other) => overlaps(box, other, 14)) || line.some((point) => touches(box, point, 16)))
        continue;
      // From the closest edge of the note to just short of the point.
      const from = {
        x: Math.min(box.right + 4, Math.max(box.left - 4, target.x)),
        y: Math.min(box.bottom + 4, Math.max(box.top - 4, target.y)),
      };
      const far = Math.hypot(target.x - from.x, target.y - from.y);
      const short = Math.max(14, ring + 5);
      if (far - short < 20) continue; // Too short to look like an arrow.
      const gap = short / far;
      const to = { x: target.x + (from.x - target.x) * gap, y: target.y + (from.y - target.y) * gap };
      // Its tip is next to the line on purpose. The rest of the arrow must not run into it.
      const shaft = trace([from, to]).filter((at) => Math.hypot(at.x - to.x, at.y - to.y) > 18);
      // Nor cross another arrow, or run through words already written.
      if (arrows.some((other) => cross({ from, to }, other))) continue;
      if (shaft.some((at) => avoid.some((other) => touches(other, at)))) continue;
      if (shaft.some((a) => line.some((b) => Math.hypot(a.x - b.x, a.y - b.y) < 9))) continue;
      return { ...box, from, to };
    }
  return undefined;
}

/** Break a note into lines of about the same length, the way someone would write it in a margin. */
export function wrap(text: string, longest = 19): string[] {
  const words = text.split(" ");
  const within = (most: number) => {
    const lines: string[] = [];
    for (const word of words) {
      const last = lines.at(-1);
      if (last !== undefined && last.length + 1 + word.length <= most)
        lines[lines.length - 1] = `${last} ${word}`;
      else lines.push(word);
    }
    return lines;
  };
  const fewest = within(longest).length;
  for (let most = 6; most < longest; most++) if (within(most).length === fewest) return within(most);
  return within(longest);
}

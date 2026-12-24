import { expect, test } from "vitest";
import { type Box, FLOOR, fit, place, trace, wrap } from "./draw";

const size = { width: 1200, height: 760 };
const words: Box = { left: 40, right: 640, top: 0, bottom: 330 };
const shapes = {
  "a spike beside the words": (i: number) => (i === 45 ? 9 : 1),
  "a spike under the words": (i: number) => (i === 10 ? 9 : 1),
  "a spike between two days at the edge of the words": (i: number) => (i === 33 ? 9 : i === 32 ? 0.2 : 1),
  "a fall to almost nothing": (i: number) => 800000 * 0.7 ** i,
  "a steady rise": (i: number) => 1 + i,
};

for (const [name, shape] of Object.entries(shapes))
  test(`the line stays clear of the words and on the page: ${name}`, () => {
    const values = Array.from({ length: 60 }, (_, i) => ({ x: (i / 59) * size.width, y: shape(i) }));
    const scale = fit(values, words, size);
    const line = trace(values.map(({ x, y }) => ({ x, y: size.height - FLOOR - y * scale })));
    const under = line.filter(({ x }) => x > words.left && x < words.right);
    expect(Math.min(...under.map((p) => p.y))).toBeGreaterThan(words.bottom + 20);
    expect(Math.min(...line.map((p) => p.y))).toBeGreaterThan(30);
    expect(Math.max(...line.map((p) => p.y))).toBeLessThanOrEqual(size.height - FLOOR);
  });

test("a note takes a free spot near its point, or none", () => {
  const line = trace([
    { x: 0, y: 600 },
    { x: 700, y: 600 },
    { x: 760, y: 60 },
    { x: 1200, y: 500 },
  ]);
  const note = { width: 180, height: 50 };
  const found = place({ x: 760, y: 60 }, note, line, [words], size, { ring: 25 });
  if (!found) throw new Error("There is plenty of room.");
  expect(
    line.some(({ x, y }) => x > found.left && x < found.right && y > found.top && y < found.bottom),
  ).toBe(false);
  expect(found.left).toBeGreaterThan(words.right);
  // The arrow stops outside the ring.
  expect(Math.hypot(found.to.x - 760, found.to.y - 60)).toBeGreaterThan(25);
  const everywhere = { left: 0, top: 0, right: size.width, bottom: size.height };
  expect(place({ x: 760, y: 60 }, note, line, [everywhere], size)).toBeUndefined();
});

test("notes break into even lines", () => {
  expect(wrap("you hear about it here")).toEqual(["you hear", "about it here"]);
  expect(wrap("down 24%")).toEqual(["down 24%"]);
  expect(wrap("“Lost 90% of its value” unbelievablylongword")).toContain("unbelievablylongword");
});

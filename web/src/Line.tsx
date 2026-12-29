import {
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { FLOOR, fit, type Placed, type Point, place, trace, wrap } from "./draw";

export interface Note {
  /** Which value it is about. */
  at: number;
  text: string;
  ring?: boolean;
  below?: boolean;
}

interface Reader {
  label: string;
  /** What a day says out loud. */
  say: (at: number) => string;
  at: number | undefined;
  move: (at: number | undefined) => void;
}

const path = (points: Point[]) =>
  points.map(({ x, y }, i) => `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`).join("");

/** A circle nobody would draw twice the same way. */
const loop = ({ x, y }: Point, r: number) =>
  `M${x + r} ${y - r * 0.3}C${x + r * 0.8} ${y - r * 1.35} ${x - r * 1.1} ${y - r * 1.15} ${x - r * 1.08} ${y + r * 0.1}` +
  `C${x - r} ${y + r * 1.2} ${x + r * 1.05} ${y + r * 1.15} ${x + r * 1.1} ${y - r * 0.05}` +
  `C${x + r * 1.1} ${y - r * 0.6} ${x + r * 0.5} ${y - r * 1.1} ${x - r * 0.1} ${y - r * 1.12}`;

function arrow({ from, to }: Placed) {
  const [dx, dy] = [to.x - from.x, to.y - from.y];
  const bend = { x: (from.x + to.x) / 2 - dy * 0.16, y: (from.y + to.y) / 2 + dx * 0.16 };
  const angle = Math.atan2(to.y - bend.y, to.x - bend.x);
  const barb = (turn: number) =>
    `M${to.x} ${to.y}L${to.x - 15 * Math.cos(angle + turn)} ${to.y - 15 * Math.sin(angle + turn)}`;
  return `M${from.x} ${from.y}Q${bend.x} ${bend.y} ${to.x} ${to.y}${barb(0.55)}${barb(-0.6)}`;
}

/**
 * Words with one thick price line behind them, drawn from zero at the bottom edge. The words go on whichever
 * side leaves the line more room, and the notes find their own free spots, so any stock's history fits.
 */
export function Line({
  values,
  notes = [],
  split,
  end = 1,
  reader,
  className = "",
  steady = false,
  under,
  children,
}: {
  values: (number | null)[];
  notes?: Note[];
  /** From here on, the line is what happened after buying. */
  split?: number;
  /** How much of the width the line crosses. */
  end?: number;
  reader?: Reader;
  className?: string;
  /** Keep the words on the left, for lines that change while someone is reading. */
  steady?: boolean;
  /** Sits in the bottom left corner, below the line. */
  under?: ReactNode;
  children: ReactNode;
}) {
  const stage = useRef<HTMLDivElement>(null);
  const words = useRef<HTMLDivElement>(null);
  const corner = useRef<HTMLDivElement>(null);
  const [box, setBox] = useState({
    width: 1200,
    height: 760,
    left: 40,
    across: 560,
    bottom: 400,
    wide: 0,
    tall: 0,
  });

  useLayoutEffect(() => {
    const [outer, inner] = [stage.current, words.current];
    if (!outer || !inner) return;
    const measure = () => {
      if (!outer.clientWidth) return;
      setBox({
        width: outer.clientWidth,
        height: outer.clientHeight,
        left: Number.parseFloat(getComputedStyle(outer).paddingLeft) || 0,
        across: inner.offsetWidth,
        bottom: inner.offsetTop + inner.offsetHeight,
        wide: corner.current?.offsetWidth ?? 0,
        tall: corner.current ? outer.clientHeight - corner.current.offsetTop : 0,
      });
    };
    measure();
    const watch = new ResizeObserver(measure);
    watch.observe(outer);
    watch.observe(inner);
    if (corner.current) watch.observe(corner.current);
    return () => watch.disconnect();
  }, []);

  const size = { width: box.width, height: box.height };
  const small = box.width < 700;
  // A narrow screen has no corner to spare, so there the whole line stays above it.
  const floor = small && box.tall ? box.tall + FLOOR : FLOOR;
  const days = values.flatMap((value, i) =>
    value === null ? [] : [{ i, x: (i / Math.max(1, values.length - 1)) * box.width * end, y: value }],
  );
  const sides = (["left", "right"] as const).map((side) => {
    const left = side === "left" ? box.left : box.width - box.left - box.across;
    const spot = { left, right: left + box.across, top: 0, bottom: box.bottom };
    return { side, spot, scale: fit(days, spot, size, floor) };
  });
  const [onLeft, onRight] = sides as [(typeof sides)[0], (typeof sides)[0]];
  const { side, spot, scale } = !steady && onRight.scale > onLeft.scale * 1.05 ? onRight : onLeft;
  const points = days.map(({ i, x, y }) => ({ i, x, y: box.height - floor - y * scale }));
  const line = trace(points);
  const text = small ? 16 : 21;
  const ring = small ? 19 : 25;
  const spotOf = (at: number) => points.find((point) => point.i === at);

  const taken = [spot];
  if (box.wide)
    taken.push({
      left: box.left,
      right: box.left + box.wide,
      top: box.height - box.tall,
      bottom: box.height,
    });
  const rings = notes.flatMap((note) => (note.ring ? (spotOf(note.at) ?? []) : []));
  for (const { x, y } of rings)
    taken.push({ left: x - ring, right: x + ring, top: y - ring, bottom: y + ring });
  const arrows: Placed[] = [];
  const written = notes.flatMap((note) => {
    const target = spotOf(note.at);
    if (!target) return [];
    const others = taken.filter(
      (other) => !(note.ring && Math.abs((other.left + other.right) / 2 - target.x) < 1),
    );
    // A narrower note may fit where a wide one does not, or much closer to its point.
    const [wide, narrow] = [19, 13].map((longest) => {
      const lines = wrap(note.text, longest);
      const size_ = {
        width: Math.max(...lines.map((l) => l.length)) * text * 0.56,
        height: lines.length * text * 1.18,
      };
      const spotted = place(target, size_, line, others, size, {
        ring: note.ring ? ring : 0,
        below: note.below,
        arrows,
      });
      if (!spotted) return undefined;
      const { from, to } = spotted;
      return { ...spotted, lines, key: note.text, reach: Math.hypot(from.x - to.x, from.y - to.y) };
    });
    const best = wide && !(narrow && narrow.reach < wide.reach / 2) ? wide : narrow;
    if (!best) return [];
    taken.push(best);
    arrows.push(best);
    return [best];
  });

  const seen = reader?.at === undefined ? undefined : spotOf(reader.at);
  const follow = (event: PointerEvent<HTMLElement>) => {
    const x = event.clientX - event.currentTarget.getBoundingClientRect().left;
    reader?.move(points.reduce((a, b) => (Math.abs(b.x - x) < Math.abs(a.x - x) ? b : a)).i);
  };
  const step = (event: KeyboardEvent) => {
    const by = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!by) return;
    event.preventDefault();
    const now = points.findIndex((point) => point.i === reader?.at);
    const next = now < 0 ? points.length - 1 + Math.min(0, by) : now + by;
    reader?.move(points[Math.min(points.length - 1, Math.max(0, next))]?.i);
  };
  const last = points.at(-1);

  return (
    <div className={`stage ${side} ${className}`} ref={stage}>
      <svg className="line" width={box.width} height={box.height} aria-hidden="true">
        <path className="road" d={path(split === undefined ? points : points.filter((p) => p.i <= split))} />
        {split !== undefined && (
          <path className="road after" pathLength={1} d={path(points.filter((p) => p.i >= split))} />
        )}
        {rings.map((at) => (
          <path key={at.x} className="pen" d={loop(at, ring)} />
        ))}
        {written.map((note) => (
          <g key={note.key} className="note">
            <path className="pen" d={arrow(note)} />
            <text fontSize={text}>
              {note.lines.map((words_, n) => (
                <tspan key={words_} x={note.left} y={note.top + text * (0.88 + n * 1.18)}>
                  {words_}
                </tspan>
              ))}
            </text>
          </g>
        ))}
        {seen && <circle className="seen" cx={seen.x} cy={seen.y} r={11} />}
      </svg>
      {reader && last && (
        <div
          className="reader"
          role="slider"
          tabIndex={0}
          aria-label={reader.label}
          aria-valuemin={0}
          aria-valuemax={values.length - 1}
          aria-valuenow={reader.at ?? last.i}
          aria-valuetext={reader.say(reader.at ?? last.i)}
          onPointerMove={follow}
          onPointerDown={follow}
          onPointerLeave={() => reader.move(undefined)}
          onKeyDown={step}
          onBlur={() => reader.move(undefined)}
        />
      )}
      <div className="words" ref={words}>
        {children}
      </div>
      {under && (
        <div className="under" ref={corner}>
          {under}
        </div>
      )}
    </div>
  );
}

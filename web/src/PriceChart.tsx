import { type KeyboardEvent, type PointerEvent, useEffect, useRef, useState } from "react";
import { day, dollars } from "./data";

const HEIGHT = 220;
const EDGE = { top: 16, right: 12, bottom: 26, left: 52 };

/** A round step that gives two to four lines above zero. */
function step(highest: number) {
  const size = 10 ** Math.floor(Math.log10(highest));
  return [0.25, 0.5, 1, 2.5].map((n) => n * size).find((n) => highest / n <= 4) ?? size;
}

export function PriceChart({
  ticker,
  sessions,
  closes,
}: {
  ticker: string;
  sessions: string[];
  closes: (number | null)[];
}) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(640);
  const [at, setAt] = useState<number | null>(null);

  useEffect(() => {
    if (!box.current) return;
    const watch = new ResizeObserver(([entry]) => entry && setWidth(Math.max(260, entry.contentRect.width)));
    watch.observe(box.current);
    return () => watch.disconnect();
  }, []);

  const points = sessions.flatMap((session, i) => {
    const close = closes[i];
    return close == null ? [] : [{ session, close, i }];
  });
  const first = points[0];
  const last = points.at(-1);
  if (!first || !last || points.length < 2) return null;

  const highest = Math.max(...points.map((p) => p.close));
  const gap = step(highest);
  const top = Math.ceil(highest / gap) * gap;
  const inner = width - EDGE.left - EDGE.right;
  const x = (i: number) => EDGE.left + (i / (sessions.length - 1)) * inner;
  // From zero, so a small wobble never looks like a crash.
  const y = (close: number) => EDGE.top + (1 - close / top) * (HEIGHT - EDGE.top - EDGE.bottom);
  const months = sessions.flatMap((session, i) =>
    i > 0 && session.slice(0, 7) !== sessions[i - 1]?.slice(0, 7) ? [{ session, i }] : [],
  );
  const shown = at === null ? undefined : points[at];
  const current = shown ?? last;

  const follow = (event: PointerEvent<HTMLElement>) => {
    const spot = event.clientX - event.currentTarget.getBoundingClientRect().left;
    const distance = points.map((p) => Math.abs(x(p.i) - spot));
    setAt(distance.indexOf(Math.min(...distance)));
  };
  const move = (event: KeyboardEvent) => {
    const by = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!by) return;
    event.preventDefault();
    setAt((now) => Math.min(points.length - 1, Math.max(0, (now ?? points.length) + by)));
  };

  return (
    <div className="chart">
      <div
        className="plot"
        ref={box}
        role="slider"
        tabIndex={0}
        aria-label={`Closing price of ${ticker}. Use the arrow keys to move through the days.`}
        aria-valuemin={0}
        aria-valuemax={points.length - 1}
        aria-valuenow={at ?? points.length - 1}
        aria-valuetext={`${dollars(current.close)} on ${day(current.session)}`}
        onPointerMove={follow}
        onPointerDown={follow}
        onPointerLeave={() => setAt(null)}
        onKeyDown={move}
        onBlur={() => setAt(null)}
      >
        <svg width={width} height={HEIGHT} aria-hidden="true">
          {Array.from({ length: Math.round(top / gap) + 1 }, (_, n) => n * gap).map((price) => (
            <g key={price}>
              <line className="grid" x1={EDGE.left} x2={width - EDGE.right} y1={y(price)} y2={y(price)} />
              <text x={EDGE.left - 8} y={y(price) + 4} textAnchor="end">
                {price ? dollars(price) : "$0"}
              </text>
            </g>
          ))}
          {months.map(({ session, i }) => (
            <text key={session} x={x(i)} y={HEIGHT - 6} textAnchor="middle">
              {day(session, { weekday: undefined, day: undefined, month: "short" })}
            </text>
          ))}
          {shown && (
            <line className="cross" x1={x(shown.i)} x2={x(shown.i)} y1={EDGE.top} y2={HEIGHT - EDGE.bottom} />
          )}
          <polyline className="line" points={points.map((p) => `${x(p.i)},${y(p.close)}`).join(" ")} />
          <circle className="end" cx={x(current.i)} cy={y(current.close)} r={5} />
        </svg>
      </div>
      <p className="readout">
        <strong>{dollars(current.close)}</strong> at the close on {day(current.session)}
      </p>
    </div>
  );
}

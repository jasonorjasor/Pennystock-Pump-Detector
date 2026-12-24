import { type ReactNode, useId } from "react";
import { outOf100 } from "./data";

const TURNS = [-14, 6, -4, 17, -9, 11, 0];
const SLOTS = Array.from({ length: 100 }, (_, i) => {
  const row = Math.floor(i / 10);
  return { i, row, x: (i % 10) * 10 + 5, y: row * 10 + 5 };
});

/**
 * 100 stocks as 100 pennies in a collector's folder. Each one that fell sharply leaves an empty slot.
 * People judge "68 of 100" better than a percentage or a score. Without a share, the folder is still full.
 */
export function Pennies({ share, children }: { share?: number; children?: ReactNode }) {
  const id = useId();
  const fell = share === undefined ? 0 : outOf100(share);
  const left = 100 - fell;
  const penny = (i: number) => `#${id}penny${(i * 5 + Math.floor(i / 10)) % TURNS.length}`;
  return (
    <figure className="leaf">
      <svg className="slots" viewBox="0 0 100 100" aria-hidden="true">
        <defs>
          <radialGradient id={`${id}rim`} cx="0.32" cy="0.26" r="0.85">
            <stop offset="0" className="glint" />
            <stop offset="0.5" className="copper" />
            <stop offset="1" className="brown" />
          </radialGradient>
          <linearGradient id={`${id}face`} x1="0.15" y1="0.1" x2="0.85" y2="0.9">
            <stop offset="0" className="copper" />
            <stop offset="0.45" className="glint" />
            <stop offset="1" className="copper" />
          </linearGradient>
          <radialGradient id={`${id}hole`} cx="0.6" cy="0.64" r="0.66">
            <stop offset="0.72" className="paper" />
            <stop offset="1" className="shade" />
          </radialGradient>
          {TURNS.map((turn, n) => (
            <g key={turn} id={`${id}penny${n}`}>
              <circle r={4.25} fill={`url(#${id}rim)`} />
              <circle r={3.45} fill={`url(#${id}face)`} className="face" />
              <g className="relief" transform={`rotate(${turn})`}>
                <text className="lit" x={-0.14} y={1.36}>
                  1¢
                </text>
                <text y={1.5}>1¢</text>
              </g>
            </g>
          ))}
        </defs>
        {SLOTS.map(({ i, x, y }) =>
          i < left ? (
            <g key={i} transform={`translate(${x} ${y})`}>
              <circle className="held" r={4.45} />
              <use href={penny(i)} />
            </g>
          ) : (
            <circle key={i} className="fell" cx={x} cy={y} r={4.35} fill={`url(#${id}hole)`} />
          ),
        )}
        {/* After every slot, so a falling penny passes in front of the ones below it. */}
        {SLOTS.slice(left).map(({ i, x, y, row }) => (
          <g key={i} transform={`translate(${x} ${y})`}>
            {/* The bottom rows let go first. Uneven delays keep it from looking like a curtain. */}
            <g className="drop" style={{ animationDelay: `${(9 - row) * 45 + ((i * 37) % 11) * 16}ms` }}>
              <use href={penny(i)} />
            </g>
          </g>
        ))}
      </svg>
      <figcaption>
        {share !== undefined && (
          <>
            <strong>{fell} of 100</strong> {children}
          </>
        )}
      </figcaption>
    </figure>
  );
}

export const Key = () => (
  <p className="key">Each penny is one stock. An empty slot is one that fell sharply.</p>
);

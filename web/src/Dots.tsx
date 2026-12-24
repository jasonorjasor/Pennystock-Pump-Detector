import { outOf100 } from "./data";

/** 100 stocks as dots. People judge "68 of 100" better than a percentage or a score. */
export function Dots({ share, who }: { share: number; who: string }) {
  const count = outOf100(share);
  return (
    <figure className="dots">
      <svg viewBox="0 0 100 100" aria-hidden="true">
        {Array.from({ length: 100 }, (_, i) => (
          <circle
            key={i}
            className={i < count ? "fell" : "held"}
            cx={(i % 10) * 10 + 5}
            cy={Math.floor(i / 10) * 10 + 5}
            r={3.4}
          />
        ))}
      </svg>
      <figcaption>
        <strong>{count} of 100</strong> {who} fell sharply
      </figcaption>
    </figure>
  );
}

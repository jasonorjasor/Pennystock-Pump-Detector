import { type Ref, useState } from "react";
import {
  day,
  dollars,
  type Found,
  type Halt,
  outOf100,
  type Prices,
  type Ratings,
  type Sign,
  type Stock,
} from "./data";
import { Line, type Note } from "./Line";
import { Outside } from "./Outside";

const BIG = 3;

/** Signs come strongest first. A long list shrinks after the third, but no warning is ever hidden. */
function Signs({ title, signs, rated }: { title: string; signs: Sign[]; rated: boolean }) {
  if (!signs.length) return null;
  const counted = rated ? signs.filter((sign) => sign.fell !== undefined) : signs;
  const untested = signs.filter((sign) => !counted.includes(sign));
  // One sign more is not worth a second list.
  const big = counted.length > BIG + 1 ? counted.slice(0, BIG) : counted;
  const small = counted.slice(big.length);
  return (
    <div className="signs">
      <h2>{title}</h2>
      {big.length > 0 && (
        <ul>
          {big.map((sign) => (
            <li key={sign.text}>
              <h3>{sign.text}</h3>
              {rated && (
                <p>
                  <b>{outOf100(sign.fell ?? 0)} of 100</b>{" "}
                  {sign.against
                    ? `fell sharply after this, against ${outOf100(sign.usual ?? 0)} for ${sign.against}.`
                    : `fell sharply after this. The usual is ${outOf100(sign.usual ?? 0)}.`}
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
      {small.length > 0 && (
        <div className="also">
          <h3>{rated ? "Also, with how often stocks fell sharply after" : "Also"}</h3>
          <ul>
            {small.map((sign) => (
              <li key={sign.text}>
                <span>{sign.text}</span>
                {rated && (
                  <span>
                    <b>{outOf100(sign.fell ?? 0)} of 100</b>, against {outOf100(sign.usual ?? 0)}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
      {untested.length > 0 && (
        <div className="also">
          <h3>Also true, but not tested on days like this</h3>
          <ul>
            {untested.map((sign) => (
              <li key={sign.text}>
                <span>{sign.text}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

/** The one fact that beats every rating: whoever holds it is stuck. */
function Stopped({ halt, checked }: { halt: Halt; checked: string }) {
  const read = new Date(checked).toLocaleString("en-US", {
    month: "long",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
    timeZone: "America/New_York",
  });
  return (
    <p>
      <strong>
        On {day(halt.since, { weekday: undefined })}, {halt.why}.
      </strong>{" "}
      Until it starts again, nobody who owns it can sell it on an exchange. This was still true on {read}, New
      York time.
    </p>
  );
}

function When({ stock, ratings }: { stock: Stock; ratings: Ratings }) {
  const filings = ratings.filings_through;
  if (!stock.session) return null;
  return (
    <p className="when">
      Uses prices through {day(stock.session)}.{" "}
      {stock.missing
        ? `Later prices were missing or incomplete (${stock.missing.map((d) => day(d, { weekday: undefined })).join(", ")}).`
        : "If it is moving today, that is not included."}{" "}
      {stock.sudden
        ? "Its past, SEC filings and reports did not change this rating, because they were not tested on days like this. "
        : stock.dear
          ? "Its SEC filings and reports were not used, because those signs were only tested on stocks at $5 or less. "
          : stock.cik !== undefined && filings
            ? `Uses SEC filings through ${day(filings)}. `
            : stock.state === "checked" && "Its SEC filings were not checked. "}
      {stock.sudden
        ? ""
        : stock.reported && ratings.reports_through
          ? `Cash and share counts come from reports filed through ${day(ratings.reports_through, { weekday: undefined })}. `
          : stock.state === "checked" &&
            !stock.dear &&
            "There are no recent numbers for its cash or share count. "}
      {stock.state === "checked" && !stock.sudden && !stock.year && "Its past year was not checked. "}
      {!ratings.halts && "Whether trading is stopped was not checked. "}
      {Boolean(stock.cik) && (
        <a href={`https://www.sec.gov/edgar/browse/?CIK=${stock.cik}`}>Read its SEC filings</a>
      )}
    </p>
  );
}

/** A new stock can look calm right up to its collapse, so a low count must not lead. */
const doubted = (stock?: Stock) => stock?.caution && !stock.level?.endsWith("igh risk");

function headline(ticker: string, stock?: Stock) {
  if (stock?.state !== "checked") return `We can't rate ${ticker}.`;
  if (doubted(stock)) return `${ticker} is new, so be extra careful.`;
  // Never good news, only no news.
  if (stock.level === "No warning signs found") return `Nothing stands out about ${ticker}.`;
  if (stock.fell !== undefined)
    return `${outOf100(stock.fell)} of 100 stocks like ${ticker} soon fell sharply.`;
  return stock.level === "Some warning signs"
    ? `${ticker} has some warning signs.`
    : `${ticker} is ${(stock.level ?? "").toLowerCase()}.`;
}

function usualFor({ sudden, dear }: Stock, ratings: Ratings) {
  if (sudden) return ratings.sudden[dear ? "dear" : "low"].usual;
  return dear ? ratings.dear.usual : ratings.usual;
}

function Meaning({ stock, usual }: { stock: Stock; usual: number }) {
  const calm = stock.level === "No warning signs found";
  const range = stock.dear ? "stocks from $5 to $20" : "penny stocks";
  const kind = stock.sudden ? `quiet ${range} that suddenly got busy` : range;
  return (
    <>
      <p>
        <strong>{calm ? "That is not a green light." : `${stock.level}.`}</strong>{" "}
        {stock.fell === undefined
          ? stock.message
          : calm || doubted(stock)
            ? `${outOf100(stock.fell)} of 100 stocks like it ${calm ? "still" : "soon"} fell sharply, against ${outOf100(usual)} for ${kind} overall.`
            : `For ${kind} overall it is ${outOf100(usual)} of 100.`}
        {stock.higher !== undefined &&
          ` Ten trading days later, ${outOf100(stock.higher)} of 100 were higher than when they started.`}
      </p>
      {stock.similar_past && (
        <p>
          That counts only stocks that also had{" "}
          {stock.similar_past === 1 ? "a warning" : "two or more warnings"} in their past
          {stock.dear ? "" : " or filings"}.
        </p>
      )}
      {stock.sudden && stock.session && (
        <p>
          It normally trades less than $250,000 a day, but not on {day(stock.session)}. These counts come only
          from days when a quiet stock got busy like that
          {stock.jumped ? " and jumped 20% or more" : ""}.
        </p>
      )}
      {stock.caution && <p>{stock.caution}</p>}
      {calm && !stock.sudden && (
        <p>
          It only means the recent price and volume look ordinary
          {stock.year || stock.cik !== undefined || stock.reported
            ? `, and nothing in its ${[stock.year && "past year", stock.cik !== undefined && "recent filings", stock.reported && "latest report"].filter(Boolean).join(" or ")} matches what this check looks for`
            : ""}
          .
        </p>
      )}
    </>
  );
}

/** What gets written on the chart: the part a promoter would show, and what the top would have cost. */
function notesFor(stock: Stock | undefined, points: { i: number; close: number }[]): Note[] {
  const last = points.at(-1);
  if (!last) return [];
  const pitch = stock?.signs.find((sign) => sign.pitch);
  const top = points.reduce((a, b) => (b.close > a.close ? b : a));
  const kept = Math.round((500 * last.close) / top.close);
  return [
    ...(pitch ? [{ at: last.i, text: `“${pitch.text}” is this bit`, ring: true }] : []),
    ...(kept <= 300 ? [{ at: top.i, text: `$500 here is ${kept ? `$${kept}` : "under $1"} now` }] : []),
  ];
}

export function Result({
  found,
  ratings,
  prices,
  heading,
  choose,
}: {
  found: Found;
  ratings: Ratings;
  prices: Prices | undefined;
  heading: Ref<HTMLHeadingElement>;
  choose: (ticker: string) => void;
}) {
  const [at, setAt] = useState<number>();
  if (found.kind === "matches" || found.kind === "unknown")
    return (
      <section className="plain">
        <h1 ref={heading} tabIndex={-1}>
          No ticker called “{found.typed}”
        </h1>
        {found.kind === "matches" ? (
          <>
            <p>Did you mean one of these?</p>
            <ul className="matches">
              {found.matches.map(({ ticker, company }) => (
                <li key={ticker}>
                  <button type="button" onClick={() => choose(ticker)}>
                    <strong>{ticker}</strong> {company}
                  </button>
                </li>
              ))}
            </ul>
          </>
        ) : (
          <p>
            It is not in the lists of ordinary shares on U.S. exchanges, so check the spelling. It may also be
            a fund, which this check does not cover. If someone told you to buy it, be extra careful: it may
            trade over the counter, where many pump-and-dump schemes happen.
          </p>
        )}
      </section>
    );

  const halt = found.halt;
  const stock = found.kind === "stock" ? found.stock : undefined;
  const company = found.kind === "stock" ? found.stock.company : found.company;
  const checked = stock?.state === "checked";
  const closes = (Object.hasOwn(prices?.closes ?? {}, found.ticker) && prices?.closes[found.ticker]) || [];
  const points = closes.flatMap((close, i) => (close === null ? [] : [{ i, close }]));
  const last = points.at(-1);
  const drawn = points.length > 1;
  const say = (i: number) => `${dollars(closes[i] ?? 0)} at the close on ${day(prices?.sessions[i] ?? "")}`;
  const signs = stock?.signs ?? [];
  const exchange = Object.hasOwn(ratings.exchanges ?? {}, found.ticker) && ratings.exchanges?.[found.ticker];
  const pitch = signs.filter((sign) => sign.pitch);
  const rest = signs.filter((sign) => !sign.pitch);

  const words = (
    <>
      <h1 ref={heading} tabIndex={-1}>
        {halt ? `Trading in ${found.ticker} is stopped.` : headline(found.ticker, stock)}
      </h1>
      {company && <p className="company">{company}</p>}
      {halt && ratings.halts && <Stopped halt={halt} checked={ratings.halts.checked} />}
      {found.kind === "other" && (
        <p>
          {found.ticker} {found.reason}
        </p>
      )}
      {stock && checked && !halt && <Meaning stock={stock} usual={usualFor(stock, ratings)} />}
      {/* "It may be halted" adds nothing once that is known. */}
      {stock && (halt ? stock.state !== "old_prices" : !checked) && <p>{stock.message}</p>}
    </>
  );
  return (
    <section className={drawn ? "result" : "result plain"}>
      {drawn ? (
        <>
          <Line
            key={found.ticker}
            values={closes}
            end={0.94}
            notes={notesFor(stock, points)}
            reader={{
              label: `Closing price of ${found.ticker}. Use the arrow keys to move through the days.`,
              say,
              at,
              move: setAt,
            }}
          >
            {words}
          </Line>
          <div className="caption">
            <p className="readout">
              {at !== undefined || !last
                ? say(at ?? 0)
                : `Three months of closing prices. Last: ${say(last.i)}.`}
            </p>
            {stock?.merged && (
              <p>
                Older prices are adjusted for a reverse split, when shares were merged together. People paid
                less than this at the time.
              </p>
            )}
          </div>
        </>
      ) : (
        <>
          {words}
          {stock && exchange && (
            <Outside ticker={found.ticker} exchange={exchange} merged={Boolean(stock.merged)} />
          )}
        </>
      )}
      <div className="evidence">
        <Signs title="What they'll tell you" signs={pitch} rated={checked} />
        <Signs
          title={pitch.length ? "What they'll leave out" : "What stands out"}
          signs={rest}
          rated={checked}
        />
        {checked && !signs.length && (
          <p>
            No single sign stands out.
            {["Raised risk", "High risk", "Very high risk"].includes(stock.level ?? "")
              ? " The rating comes from the mix of its price and volume."
              : ""}
          </p>
        )}
        {checked &&
          [...new Set(signs.flatMap((sign) => sign.note ?? []))].map((note) => <p key={note}>{note}</p>)}
        {stock && <When stock={stock} ratings={ratings} />}
      </div>
    </section>
  );
}

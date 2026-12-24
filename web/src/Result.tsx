import { type Ref, useId } from "react";
import { day, type Found, outOf100, type Prices, type Ratings, type Sign, type Stock } from "./data";
import { Key, Pennies } from "./Pennies";
import { PriceChart } from "./PriceChart";

const TONE = {
  "Very high risk": "danger",
  "High risk": "danger",
  "Raised risk": "caution",
  "Some warning signs": "caution",
  // Never green: finding nothing is not good news, only no news.
  "No warning signs found": "neutral",
} as const;

function Mark({ tone }: { tone: string }) {
  return (
    <svg className="mark" viewBox="0 0 24 24" aria-hidden="true">
      {tone === "neutral" ? (
        <path
          d="M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M8 12h8"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
        />
      ) : (
        <path d="M12 2 23 21H1zM11 9v6h2V9zm0 7.5v2h2v-2z" fill="currentColor" fillRule="evenodd" />
      )}
    </svg>
  );
}

function SignRow({ sign, rated }: { sign: Sign; rated: boolean }) {
  if (!rated) return <li>{sign.text}</li>;
  return (
    <li>
      <h4>{sign.text}</h4>
      <div className="meter" aria-hidden="true">
        <span className="fill" style={{ width: `${sign.fell * 100}%` }} />
        <span className="usual" style={{ left: `${sign.usual * 100}%` }} />
      </div>
      <p>
        {outOf100(sign.fell)} of 100 fell sharply after this, against {outOf100(sign.usual)} for{" "}
        {sign.against ?? "penny stocks overall"}.
      </p>
    </li>
  );
}

function When({ stock, filings }: { stock: Stock; filings: string | null }) {
  if (!stock.session) return null;
  return (
    <p className="when">
      Uses prices through {day(stock.session)}.{" "}
      {stock.missing
        ? `Later prices were missing or incomplete (${stock.missing.map((d) => day(d, { weekday: undefined })).join(", ")}).`
        : "If it is moving today, that is not included."}{" "}
      {stock.cik !== undefined && filings
        ? `Uses SEC filings through ${day(filings)}.`
        : stock.state === "checked" && "Its SEC filings were not checked."}{" "}
      {Boolean(stock.cik) && (
        <a href={`https://www.sec.gov/edgar/browse/?CIK=${stock.cik}`}>Read its SEC filings</a>
      )}
    </p>
  );
}

function Verdict({ level }: { level: NonNullable<Stock["level"]> }) {
  return (
    <p className={`verdict ${TONE[level]}`}>
      <Mark tone={TONE[level]} />
      {level}
    </p>
  );
}

function Compare({ ticker, stock, usual }: { ticker: string; stock: Stock; usual: number }) {
  if (stock.fell === undefined) return null;
  return (
    <div className="folder open">
      <Pennies share={stock.fell}>
        stocks that looked like {ticker}
        {stock.similar_filing && " and had a filing like this"} fell sharply
      </Pennies>
      <Pennies share={usual}>penny stocks overall fell sharply</Pennies>
      <Key />
    </div>
  );
}

function Meaning({ stock }: { stock: Stock }) {
  return (
    <>
      {stock.higher === undefined ? (
        <p className="lead">{stock.message}</p>
      ) : (
        <p className="lead">
          Ten trading days later, {outOf100(stock.higher)} of 100 stocks like it were higher than when they
          started.
        </p>
      )}
      {stock.level === "No warning signs found" && (
        <p className="lead">
          This does not mean the stock is safe. It only means its recent price and volume look ordinary
          {stock.cik !== undefined
            ? ", and it has no recent filing of the two kinds this check looks for"
            : ""}
          .
        </p>
      )}
    </>
  );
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
  const label = useId();
  if (found.kind === "matches" || found.kind === "unknown")
    return (
      <section className="result" aria-labelledby={label}>
        <h2 id={label} ref={heading} tabIndex={-1}>
          No ticker called “{found.typed}”
        </h2>
        {found.kind === "matches" ? (
          <>
            <p className="lead">Did you mean one of these?</p>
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
          <p className="lead">
            It is not in the lists of ordinary shares on U.S. exchanges, so check the spelling. It may also be
            a fund, which this check does not cover. If someone told you to buy it, be extra careful: it may
            trade over the counter, where many pump-and-dump schemes happen.
          </p>
        )}
      </section>
    );

  const stock = found.kind === "stock" ? found.stock : undefined;
  const notes = new Set(stock?.signs.flatMap((sign) => sign.note ?? []));
  const closes = prices?.closes[found.ticker];
  const checked = stock?.state === "checked";
  const chart = prices && closes;
  return (
    <section className="result" aria-labelledby={label}>
      <div className="summary" key={found.ticker}>
        <div className="says">
          <h2 id={label} ref={heading} tabIndex={-1}>
            {found.ticker} <span>{stock ? stock.company : found.kind === "other" && found.company}</span>
          </h2>
          {checked && <Verdict level={stock.level ?? "Some warning signs"} />}
        </div>
        {checked && <Compare ticker={found.ticker} stock={stock} usual={ratings.usual} />}
        <div className="means">
          {found.kind === "other" && (
            <p className="lead">
              {found.ticker} {found.reason}
            </p>
          )}
          {stock && (checked ? <Meaning stock={stock} /> : <p className="lead">{stock.message}</p>)}
          {stock && <When stock={stock} filings={ratings.filings_through} />}
        </div>
      </div>
      <div className="evidence">
        {stock && (checked || stock.signs.length > 0) && (
          <div>
            <h3>What stands out</h3>
            {stock.signs.length ? (
              <ul className={checked ? "signs" : "plain"}>
                {stock.signs.map((sign) => (
                  <SignRow key={sign.text} sign={sign} rated={checked} />
                ))}
              </ul>
            ) : (
              <p>
                No single sign stands out.
                {stock.level === "Raised risk" ||
                stock.level === "High risk" ||
                stock.level === "Very high risk"
                  ? " The rating comes from the mix of its price and volume."
                  : ""}
              </p>
            )}
            {checked &&
              [...notes].map((note) => (
                <p className="note" key={note}>
                  <strong>About the filing:</strong> {note}
                </p>
              ))}
          </div>
        )}
        {chart && (
          <div>
            <h3>Price over the last three months</h3>
            <PriceChart
              key={found.ticker}
              ticker={found.ticker}
              sessions={prices.sessions}
              closes={closes}
              merged={stock?.merged}
            />
          </div>
        )}
      </div>
    </section>
  );
}

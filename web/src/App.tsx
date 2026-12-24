import { type FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { clean, day, find, load, outOf100, type Prices, type Ratings, suggest } from "./data";
import { Key, Pennies } from "./Pennies";
import { Result } from "./Result";

const TITLE = "Check a penny stock before you buy";
const fromAddress = () => clean(new URLSearchParams(window.location.search).get("stock") ?? "");

export function App() {
  const [ratings, setRatings] = useState<Ratings>();
  const [prices, setPrices] = useState<Prices>();
  const [failed, setFailed] = useState(false);
  const [asked, setAsked] = useState(fromAddress);
  const [typed, setTyped] = useState(asked);
  const heading = useRef<HTMLHeadingElement>(null);
  const moved = useRef(false);

  useEffect(() => {
    load<Ratings>("ratings").then(setRatings, () => setFailed(true));
    // The page is complete without the chart, so a problem here stays quiet.
    load<Prices>("prices").then(setPrices, () => undefined);
    const back = () => {
      setAsked(fromAddress());
      setTyped(fromAddress());
    };
    window.addEventListener("popstate", back);
    return () => window.removeEventListener("popstate", back);
  }, []);

  const choose = useCallback((wanted: string) => {
    const next = clean(wanted);
    if (!next) return;
    if (next !== fromAddress()) window.history.pushState(null, "", `?stock=${encodeURIComponent(next)}`);
    moved.current = true;
    setTyped(next);
    setAsked(next);
  }, []);

  const found = useMemo(() => (ratings && asked ? find(ratings, asked) : undefined), [ratings, asked]);
  const options = useMemo(() => (ratings ? suggest(ratings, typed) : []), [ratings, typed]);

  useEffect(() => {
    document.title = found?.kind === "stock" ? `${found.ticker}: ${found.stock.level ?? "not rated"}` : TITLE;
    // Only after a search, so opening the page never jumps.
    if (found && moved.current) heading.current?.focus();
    moved.current = false;
  }, [found]);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    choose(typed);
  };

  const riskiest = ratings && ratings.riskiest.length > 0 && (
    <div className="riskiest">
      <p id="riskiest">Highest risk at the last close</p>
      <ul className="tape" aria-labelledby="riskiest">
        {ratings.riskiest.map((ticker) => (
          <li key={ticker}>
            <button type="button" onClick={() => choose(ticker)}>
              {ticker}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );

  return (
    <main>
      {ratings?.demo && (
        <p className="demo">Example data. These companies are made up; the past rates are real.</p>
      )}
      <div className={asked ? "wrap top" : "wrap top home"}>
        <header>
          <h1>{asked ? <a href="./">{TITLE}</a> : TITLE}</h1>
          {!asked && (
            <p className="lede">
              See the warning signs, and how often stocks like it fell sharply within ten trading days.
            </p>
          )}
          <form onSubmit={submit}>
            <label htmlFor="stock">Ticker or company name</label>
            <div className="search">
              <input
                id="stock"
                value={typed}
                onChange={(event) => setTyped(event.target.value)}
                list="options"
                maxLength={60}
                autoComplete="off"
                autoCapitalize="characters"
                spellCheck={false}
              />
              <datalist id="options">
                {options.map(({ ticker, company }) => (
                  <option key={ticker} value={ticker}>
                    {company}
                  </option>
                ))}
              </datalist>
              <button type="submit" disabled={!ratings}>
                Check it
              </button>
            </div>
          </form>
          {failed && (
            <p role="alert" className="problem">
              The ratings could not be loaded. Run <code>python observatory.py page --update</code>, then
              reload this page.
            </p>
          )}
          {!asked && riskiest}
        </header>
        {!asked && !failed && (
          <div className="folder">
            <Pennies share={ratings?.doubled}>
              penny stocks that had just doubled in six days soon fell sharply
            </Pennies>
            <Key />
          </div>
        )}
      </div>

      {ratings && found && (
        <div className="wrap">
          <Result found={found} ratings={ratings} prices={prices} heading={heading} choose={choose} />
          {riskiest}
        </div>
      )}

      <section className="ask">
        <div className="wrap">
          <h2>Before you buy, ask yourself</h2>
          <dl>
            <div>
              <dt>Who told me about this?</dt>
              <dd>Be careful with strangers, group chats, and posts that promise a big move.</dd>
            </div>
            <div>
              <dt>Why is it going up?</dt>
              <dd>Look for a real company filing, not a post about one.</dd>
            </div>
            <div>
              <dt>Am I late?</dt>
              <dd>
                {ratings
                  ? `Of penny stocks that had just doubled in six days, ${outOf100(ratings.doubled)} of 100 soon fell sharply.`
                  : "Most penny stocks that had just doubled soon fell sharply."}
              </dd>
            </div>
            <div>
              <dt>Would I still want it if it had not already gone up?</dt>
              <dd>If the answer is no, the rise is what is selling it to you.</dd>
            </div>
          </dl>
          <p className="help">
            Official help:{" "}
            <a href="https://www.investor.gov/protect-your-investments/fraud/types-fraud/microcap-fraud">
              how these scams work
            </a>
            , <a href="https://www.sec.gov/edgar/search/">company filings</a>,{" "}
            <a href="https://www.sec.gov/tcr">report a scam to the SEC</a>
          </p>
        </div>
      </section>

      <div className="wrap end">
        {ratings && (
          <details>
            <summary>How this works, and what it cannot tell you</summary>
            <p>
              <strong>“Fell sharply”</strong> means a big drop within ten trading days: more than 10% the next
              day, 15% after five days, 20% after ten, or 25% at any close. A jump that fully reversed counts
              too.
            </p>
            <p>
              <strong>The numbers</strong> are counts from {ratings.past.days.toLocaleString("en-US")} past
              days on {ratings.past.stocks.toLocaleString("en-US")} stocks,{" "}
              {day(ratings.past.first, { weekday: undefined, year: "numeric" })} to{" "}
              {day(ratings.past.last, { weekday: undefined, year: "numeric" })}. A machine learning model
              groups stocks that looked alike, and it had not been trained on those days. It is still being
              tested on new days, so this may change.
            </p>
            <p>
              <strong>SEC filings</strong> are checked for two papers that often came before sharp falls: a
              plan to put more shares up for sale, and a notice that a financial report will be late. Four
              other kinds were tested and did not help.
            </p>
            <p>
              <strong>It cannot tell you</strong> whether a stock is being manipulated, why it moved, or what
              will happen to this one. It leaves out companies that were delisted before late 2026, so real
              results were probably worse.
            </p>
          </details>
        )}
        <footer>
          {ratings && (
            <p>
              {ratings.rated.toLocaleString("en-US")} stocks rated, with prices through {day(ratings.session)}
              .
            </p>
          )}
          <p>This is not financial advice.</p>
        </footer>
      </div>
    </main>
  );
}

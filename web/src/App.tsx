import { type FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  age,
  clean,
  day,
  find,
  load,
  outOf100,
  type Prices,
  type Ratings,
  suggest,
  type Trades,
} from "./data";
import { Game } from "./Game";
import { Heard } from "./Heard";
import { Line } from "./Line";
import { Result } from "./Result";
import { SendBack } from "./SendBack";
import { Talk } from "./Talk";

const TITLE = "You are not early: check a penny stock before you buy";
const fromAddress = () => clean(new URLSearchParams(window.location.search).get("stock") ?? "");
const date = (session: string) => day(session, { weekday: undefined, year: "numeric" });

export function App() {
  const [ratings, setRatings] = useState<Ratings>();
  const [prices, setPrices] = useState<Prices>();
  const [trades, setTrades] = useState<Trades>();
  const [failed, setFailed] = useState(false);
  const [asked, setAsked] = useState(fromAddress);
  const [typed, setTyped] = useState(asked);
  const heading = useRef<HTMLHeadingElement>(null);
  const box = useRef<HTMLInputElement>(null);
  const moved = useRef(false);

  useEffect(() => {
    // The page is complete without the chart or the game, so problems there stay quiet.
    load<Ratings>("ratings").then(
      (found) => {
        setRatings(found);
        // The published page has no prices to ask for.
        if (!found.online) load<Prices>("prices").then(setPrices, () => undefined);
      },
      () => setFailed(true),
    );
    load<Trades>("trades").then(setTrades, () => undefined);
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
    const known = found?.kind === "stock" || found?.kind === "other" ? found : undefined;
    const rating = known?.kind === "stock" ? (known.stock.level ?? "not rated") : undefined;
    const verdict = known?.halt ? "trading is stopped" : rating;
    document.title = known && verdict ? `${known.ticker}: ${verdict}` : TITLE;
    // Only after a search, so opening the page never jumps.
    if (found && moved.current) {
      window.scrollTo(0, 0);
      heading.current?.focus();
    }
    moved.current = false;
  }, [found]);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    choose(typed);
  };

  const search = (
    <form onSubmit={submit}>
      <label htmlFor="stock">{asked ? "Check another" : "What did they tell you to buy?"}</label>
      <div className="search">
        <input
          id="stock"
          ref={box}
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
          list="options"
          placeholder="Ticker or name"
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
  );
  const problem = failed && (
    <p role="alert">
      The ratings could not be loaded.{" "}
      {["127.0.0.1", "localhost"].includes(window.location.hostname) ? (
        <>
          Run <code>python observatory.py page --update</code>, then reload this page.
        </>
      ) : (
        "Try again in a few minutes."
      )}
    </p>
  );
  const riskiest = ratings && ratings.riskiest.length > 0 && (
    <p className="riskiest">
      Just went up, and riskiest:{" "}
      {ratings.riskiest.slice(0, 5).map((ticker) => (
        <button key={ticker} type="button" onClick={() => choose(ticker)}>
          {ticker}
        </button>
      ))}
    </p>
  );
  const doubling = ratings?.doubling;
  const fallen = doubling && Math.round((1 - (doubling.path[doubling.before + doubling.hold] ?? 1)) * 100);

  return (
    <main>
      {ratings?.demo && (
        <p className="demo">Example data. These companies are made up; the past rates are real.</p>
      )}
      {ratings && !ratings.demo && age(ratings.session) > 5 && (
        <p className="demo">
          These ratings are {Math.floor(age(ratings.session))} days old, so a stock may look very different
          now.
        </p>
      )}
      {asked ? (
        <>
          <header className="bar">
            <a href="./">You are not early</a>
            {search}
          </header>
          {problem}
          {ratings && found && (
            <Result found={found} ratings={ratings} prices={prices} heading={heading} choose={choose} />
          )}
          {found && <div className="more">{riskiest}</div>}
        </>
      ) : (
        <Line
          className="home"
          under={
            <>
              {search}
              {problem || riskiest}
            </>
          }
          values={doubling?.path ?? []}
          notes={
            doubling
              ? [
                  { at: doubling.before, text: "you hear about it here", ring: true },
                  { at: doubling.before + doubling.hold, text: `two weeks later, down ${fallen}%` },
                  { at: doubling.before - 6, text: "nobody texts you here", below: true },
                ]
              : []
          }
        >
          <h1>You are not early.</h1>
          <p>
            {doubling
              ? `This is the usual path of ${doubling.stocks} real penny stocks that doubled in six days. When you hear that one doubled, you're standing at the top.`
              : "When you hear that a penny stock doubled, you're usually standing at the top."}
          </p>
        </Line>
      )}
      {!asked && <Talk />}
      {!asked && ratings && trades && trades.trades.length > 0 && (
        <Game
          trades={trades}
          doubling={ratings.doubling}
          madeUp={Boolean(ratings.demo || ratings.online)}
          check={() => {
            box.current?.focus();
            window.scrollTo(0, 0);
          }}
        />
      )}
      {(!asked || found) && <Heard />}
      <SendBack />
      <div className="end">
        {ratings && (
          <details>
            <summary>How this works, and what it can't tell you</summary>
            <p>
              <strong>“Fell sharply”</strong> means a big drop within ten trading days: more than 10% the next
              day, 15% after five days, 20% after ten, or 25% at any close. A jump that fully reversed counts
              too.
            </p>
            <p>
              <strong>The big line</strong> takes {ratings.doubling.stocks} stocks, lines them up on the first
              day each had doubled, and shows the middle one on every day around it. Lining them up that way
              is what makes the peak so sharp. The fall after it is the finding: ten trading days later,{" "}
              {outOf100(ratings.doubling.lower)} of 100 were lower. That you hear about a stock at the top is
              our view. The closest we measured is that Reddit named these stocks far more often once they had
              jumped.
            </p>
            <p>
              <strong>The counts</strong> come from {ratings.past.days.toLocaleString("en-US")} past days on{" "}
              {ratings.past.stocks.toLocaleString("en-US")} stocks, {date(ratings.past.first)} to{" "}
              {date(ratings.past.last)}. A machine learning model groups stocks that looked alike, and it had
              not been trained on those days. It is still being tested on new days, so this may change.
            </p>
            <p>
              <strong>Stocks from $5 to $20</strong> have their own model and counts, from{" "}
              {ratings.dear.days.toLocaleString("en-US")} past days on{" "}
              {ratings.dear.stocks.toLocaleString("en-US")} stocks. Sharp falls are less than half as common
              there. Only the price signs and two signs from the past year passed the same test, so their SEC
              filings and reports are not used.
            </p>
            <p>
              <strong>Quiet stocks that suddenly get busy</strong> have their own counts too. They normally
              trade less than $250,000 a day, and had a day with more. Of{" "}
              {ratings.sudden.low.days.toLocaleString("en-US")} such days at $5 or less,{" "}
              {outOf100(ratings.sudden.low.usual)} of 100 were followed by a sharp fall. From $5 to $20 it was{" "}
              {outOf100(ratings.sudden.dear.usual)} of 100 of{" "}
              {ratings.sudden.dear.days.toLocaleString("en-US")}. When one also jumped, only other jumps are
              counted, because the model alone was too calm about them.
            </p>
            <p>
              <strong>Its SEC filings</strong> are checked for two papers that often came before sharp falls:
              a plan to put more shares up for sale, and a notice that a financial report will be late.
            </p>
            <p>
              <strong>Its past year</strong> is checked for three things: it first traded less than a year
              ago, it already doubled within days once, or, at $5 or less, it lost 90% or more.
            </p>
            <p>
              <strong>Its latest report</strong> is checked for under six months of cash, and for at least 1.5
              times as many shares as a year before. Either one alone is named but does not raise the rating,
              because it made little difference. These numbers can be several months old.
            </p>
            <p>
              <strong>What we left out.</strong> Every sign from its filings, past and reports had to pass a
              test whose rules were set before looking at the results. Ten others did not pass, such as owing
              more than the company owns. There is no social media score either. After unusually busy days on
              Reddit, sharp falls were a little more common, but so were big rises. When the price still
              looked calm, the talk told us nothing extra.
            </p>
            <p>
              <strong>Whether trading is stopped</strong> is read from the exchange once a day, so a stop that
              began after that is missing.
            </p>
            <p>
              <strong>It can't tell you</strong> whether a stock is being manipulated, why it moved, or what
              will happen to this one. These numbers leave out companies that had been delisted by late 2026.
              When we added 353 of them back as a check, sharp falls were slightly more common.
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
          <p>
            <a href="https://github.com/jasonorjasor/Pennystock-Pump-Detector">
              See how it was built and tested
            </a>
          </p>
        </footer>
      </div>
    </main>
  );
}

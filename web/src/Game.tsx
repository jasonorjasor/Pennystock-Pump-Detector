import { useState } from "react";
import { type Doubling, day, outOf100, type Trade, type Trades } from "./data";
import { Line } from "./Line";

const STAKE = 500;

/** Whole dollars, with a real minus sign. */
const usd = (amount: number) =>
  `${Math.round(amount) < 0 ? "−" : ""}$${Math.abs(Math.round(amount)).toLocaleString("en-US")}`;
const worth = (trade: Trade) => STAKE * (trade.path.at(-1) ?? 1);
const moved = (trade: Trade) => {
  const change = Math.round((worth(trade) / STAKE - 1) * 100);
  return change < 0 ? `down ${-change}%` : change ? `up ${change}%` : "flat";
};
const month = (session: string) => day(session, { weekday: undefined, day: undefined, year: "numeric" });

function shuffled(trades: Trade[]) {
  const deck = [...trades];
  for (let i = deck.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [deck[i], deck[j]] = [deck[j] as Trade, deck[i] as Trade];
  }
  return deck;
}

/** Buy real stocks that had just doubled, with pretend money. The page's argument, made by the reader's own finger. */
export function Game({
  trades,
  doubling,
  madeUp,
  check,
}: {
  trades: Trades;
  doubling: Doubling;
  madeUp: boolean;
  check: () => void;
}) {
  const [deck, setDeck] = useState(() => shuffled(trades.trades));
  const [buys, setBuys] = useState(0);
  const [stopped, setStopped] = useState(false);
  const pick = (n: number) => deck[n % deck.length] as Trade;
  const bought = Array.from({ length: buys }, (_, n) => pick(n));
  const shown = pick(Math.max(0, buys - 1));
  const paid = STAKE * buys;
  const left = bought.reduce((sum, trade) => sum + worth(trade), 0);
  const total = Math.round(left - paid);
  const enough = buys >= doubling.buys;

  const again = () => {
    setDeck(shuffled(trades.trades));
    setBuys(0);
    setStopped(false);
  };

  return (
    <section className="game" id="buy" aria-labelledby="game">
      <div className="play">
        <Line
          key={`${buys}${shown.ticker}`}
          values={buys ? shown.path : shown.path.map((value, i) => (i > trades.before ? null : value))}
          split={buys ? trades.before : undefined}
          end={0.97}
          steady
          notes={[
            { at: trades.before, text: buys ? "you bought here" : "you are here", ring: true },
            ...(buys ? [{ at: shown.path.length - 1, text: moved(shown) }] : []),
          ]}
        >
          <h2 id="game">
            {buys ? (
              <span className="total">{`${total > 0 ? "+" : ""}${usd(total)}`}</span>
            ) : (
              "This one just doubled. Buy it?"
            )}
          </h2>
          <div>
            {!buys && (
              <p>
                {madeUp
                  ? "It's a made-up stock, because we may not republish real prices."
                  : "It's a real stock from the past year and a half."}{" "}
                Press the button and see what it did over the next two weeks. The money is pretend.
              </p>
            )}
            {buys > 0 && !stopped && (
              <p>
                {shown.ticker} doubled in {month(shown.session)}. Two weeks later your {usd(STAKE)} was{" "}
                {usd(worth(shown))}.
                {worth(shown) > STAKE && total > 0 && " This is the one you'd tell your friends about."}
              </p>
            )}
            {stopped && (
              <p>
                {total < 0
                  ? `You stopped with ${usd(left)} of your ${usd(paid)}. Not pressing the button was free.`
                  : `You stopped with ${usd(left)} from ${usd(paid)}. Leaving is the hard part.`}
              </p>
            )}
            {enough && (
              <p>
                {madeUp ? "With real stocks, we" : "We"} played this out 20,000 times. After {doubling.buys}{" "}
                buys, {outOf100(doubling.runs_lost)} of 100 runs had lost money.
              </p>
            )}
          </div>
        </Line>
        {/* The line is drawn anew for each stock, so what happened is announced from here instead. */}
        <p role="status" className="unseen">
          {buys > 0 && `${shown.ticker} went ${moved(shown)}. ${usd(paid)} in, ${usd(left)} left.`}
        </p>
        <div className="press">
          {stopped ? (
            <>
              <button type="button" className="buy" onClick={check}>
                Check a real one
              </button>
              <button type="button" className="walk" onClick={again}>
                Start again
              </button>
            </>
          ) : (
            <>
              <button type="button" className="buy" onClick={() => setBuys(buys + 1)}>
                {buys === 0 ? `Buy ${usd(STAKE)}` : total < 0 ? "Win it back" : "Buy another"}
              </button>
              {buys > 0 && (
                <button type="button" className="walk" onClick={() => setStopped(true)}>
                  Walk away
                </button>
              )}
            </>
          )}
          <p>Bought at the close on the day it doubled, sold ten trading days later. No fees counted.</p>
        </div>
      </div>
      <div className="slip">
        <h3>Your trades</h3>
        {buys === 0 && <p>Nothing yet, so you're ahead of most people.</p>}
        <ol>
          {bought
            .map((trade, n) => ({ trade, n }))
            .slice(-6)
            .reverse()
            .map(({ trade, n }) => (
              <li key={n}>
                <b>{trade.ticker}</b> <b>{usd(worth(trade))}</b>
                <span>
                  {month(trade.session)}, {moved(trade)}
                </span>
              </li>
            ))}
        </ol>
        {buys > 0 && (
          <p className="sum">
            {usd(paid)} in, {usd(left)} left
          </p>
        )}
      </div>
    </section>
  );
}

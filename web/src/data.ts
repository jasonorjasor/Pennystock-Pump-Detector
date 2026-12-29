/** The files `observatory.py` saves, and how a typed name is matched to them. */

export interface Sign {
  text: string;
  /** Share of past days with this sign that were followed by a sharp fall. Missing when it was not tested on such days. */
  fell?: number;
  /** The same share for the stocks it is compared with. */
  usual?: number;
  /** Who it is compared with, when that is not penny stocks overall. */
  against?: string;
  /** What the sign does and does not mean. */
  note?: string;
  /** A rise, which is what someone selling the stock would show you. */
  pitch?: boolean;
}

export interface Stock {
  company?: string;
  state: "checked" | "not_covered" | "no_prices" | "too_little_history" | "old_prices";
  level?: "Very high risk" | "High risk" | "Raised risk" | "Some warning signs" | "No warning signs found";
  session?: string;
  missing?: string[];
  message: string;
  fell?: number;
  higher?: number;
  /** The company's number at the SEC. Without one, its filings were not checked. Made-up companies have 0. */
  cik?: number;
  /** Its past year of prices was looked at. */
  year?: boolean;
  /** Its cash or share count was in a recent report. */
  reported?: boolean;
  /** Warnings in its past or filings, 2 meaning two or more. `fell` and `higher` count only days with as many. */
  similar_past?: 1 | 2;
  /** Costs more than $5, so its counts come from stocks between $5 and $20. */
  dear?: boolean;
  /** Normally trades little, but not on its last day. Its counts come from days like that. */
  sudden?: boolean;
  /** It also jumped that day, and its counts come from such jumps. */
  jumped?: boolean;
  /** Why a low count means little for this one. */
  caution?: string;
  /** Shares were merged during the chart, so its older prices are not what people paid. */
  merged?: boolean;
  signs: Sign[];
}

/** What followed on the first day each stock had doubled in six sessions. */
export interface Doubling {
  stocks: number;
  /** Stocks with a price on the day that has the fewest. */
  fewest: number;
  /** Days of `path` before the doubling, whose own value is 1. */
  before: number;
  /** Trading days a pretend trade lasts. */
  hold: number;
  path: number[];
  /** Share that was lower after `hold` days. */
  lower: number;
  buys: number;
  /** Share of runs of `buys` random trades that lost money. */
  runs_lost: number;
}

/** A stock nobody can trade right now. */
export interface Halt {
  since: string;
  why: string;
}

export interface Ratings {
  /** Set only in `web/demo`, whose companies are made up. */
  demo?: boolean;
  /** Set on the published page, which may not show Yahoo's prices. */
  online?: boolean;
  /** TradingView's name for each stock's exchange. Only on the published page. */
  exchanges?: Record<string, string>;
  session: string;
  usual: number;
  rated: number;
  /** The same for stocks from $5 to $20. */
  dear: { usual: number; days: number; stocks: number; first: string; last: string };
  /** The same for quiet stocks on the day they got busy, at $5 or less and above. */
  sudden: Record<"low" | "dear", { usual: number; days: number; stocks: number }> & {
    first: string;
    last: string;
  };
  doubling: Doubling;
  past: { days: number; stocks: number; first: string; last: string };
  /** The riskiest stocks among those that went up lately. */
  riskiest: string[];
  /** Last date of the SEC filings used, or null when none were. */
  filings_through: string | null;
  /** Last filing date of the company reports used for cash and share counts, or null when none were. */
  reports_through: string | null;
  /** Trading stops still in force when the list was read, or null when it could not be. */
  halts: { checked: string; stopped: Record<string, Halt> } | null;
  stocks: Record<string, Stock>;
  /** Listed securities the check leaves out: company name, and a key of `reasons`. */
  others: Record<string, [string, string]>;
  reasons: Record<string, string>;
}

export interface Prices {
  sessions: string[];
  closes: Record<string, (number | null)[]>;
}

export interface Trade {
  ticker: string;
  /** The day it had doubled, and was bought. */
  session: string;
  /** Closes with that day as 1. The last one is the sale. */
  path: (number | null)[];
}

/** Single stocks' prices, so this file stays on the computer that made it. */
export interface Trades {
  before: number;
  trades: Trade[];
}

export interface Match {
  ticker: string;
  company: string;
}

export type Found =
  | { kind: "stock"; ticker: string; stock: Stock; halt?: Halt }
  | { kind: "other"; ticker: string; company: string; reason: string; halt?: Halt }
  | { kind: "matches"; typed: string; matches: Match[] }
  | { kind: "unknown"; typed: string };

export async function load<T>(name: "ratings" | "prices" | "trades"): Promise<T> {
  const response = await fetch(`data/${name}.json`);
  if (!response.ok) throw new Error(`${name}: ${response.status}`);
  return response.json();
}

/** Exchange lists write names as "Plug Power, Inc. - Common Stock". */
const plain = (company = "") => company.split(" - ")[0] ?? "";

export const clean = (typed: string) => typed.trim().replace(/^\$/, "").toUpperCase();

export function suggest(ratings: Ratings, typed: string, limit = 8): Match[] {
  const wanted = clean(typed);
  if (!wanted) return [];
  const start: Match[] = [];
  const inside: Match[] = [];
  const add = (ticker: string, name?: string) => {
    const company = plain(name);
    if (ticker.startsWith(wanted)) start.push({ ticker, company });
    else if (wanted.length > 2 && company.toUpperCase().includes(wanted)) inside.push({ ticker, company });
  };
  for (const [ticker, stock] of Object.entries(ratings.stocks)) add(ticker, stock.company);
  for (const [ticker, [company]] of Object.entries(ratings.others)) add(ticker, company);
  start.sort((a, b) => a.ticker.length - b.ticker.length || a.ticker.localeCompare(b.ticker));
  return [...start, ...inside].slice(0, limit);
}

export function find(ratings: Ratings, typed: string): Found {
  const ticker = clean(typed);
  const stops = ratings.halts?.stopped ?? {};
  const halt = Object.hasOwn(stops, ticker) ? stops[ticker] : undefined;
  const stock = Object.hasOwn(ratings.stocks, ticker) ? ratings.stocks[ticker] : undefined;
  if (stock) return { kind: "stock", ticker, stock: { ...stock, company: plain(stock.company) }, halt };
  const other = Object.hasOwn(ratings.others, ticker) ? ratings.others[ticker] : undefined;
  if (other)
    return { kind: "other", ticker, company: plain(other[0]), reason: ratings.reasons[other[1]] ?? "", halt };
  const matches = suggest(ratings, typed);
  return matches.length ? { kind: "matches", typed: ticker, matches } : { kind: "unknown", typed: ticker };
}

/** A share of past days as a count out of 100, never rounded to certainty. */
export const outOf100 = (share: number) => Math.min(99, Math.max(1, Math.round(share * 100)));

/** Dates are sessions, not moments, so the reader's time zone must not shift them. */
/** Days since the ratings' last close, by the reader's own clock. No close is earlier than 17:00 UTC. */
export const age = (session: string, now = Date.now()) =>
  (now - Date.parse(`${session}T17:00:00Z`)) / 86_400_000;

export const day = (session: string, style: Intl.DateTimeFormatOptions = {}) =>
  new Date(`${session}T00:00:00Z`).toLocaleDateString("en-US", {
    weekday: "long",
    month: "long",
    day: "numeric",
    ...style,
    timeZone: "UTC",
  });

export const dollars = (price: number) =>
  price.toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: price < 1 ? 3 : 2,
  });

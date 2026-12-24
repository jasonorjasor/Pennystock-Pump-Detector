/** The two files `observatory.py` saves after each close, and how a typed name is matched to them. */

export interface Sign {
  text: string;
  /** Share of past days with this sign that were followed by a sharp fall. */
  fell: number;
  /** The same share for the stocks it is compared with. */
  usual: number;
  /** Who it is compared with, when that is not penny stocks overall. */
  against?: string;
  /** What the sign does and does not mean. */
  note?: string;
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
  /** `fell` and `higher` count only past days that also had such a filing. */
  similar_filing?: boolean;
  /** Shares were merged during the chart, so its older prices are not what people paid. */
  merged?: boolean;
  signs: Sign[];
}

export interface Ratings {
  /** Set only in `web/demo`, whose companies are made up. */
  demo?: boolean;
  session: string;
  usual: number;
  rated: number;
  doubled: number;
  past: { days: number; stocks: number; first: string; last: string };
  riskiest: string[];
  /** Last date of the SEC filings used, or null when none were. */
  filings_through: string | null;
  stocks: Record<string, Stock>;
  /** Listed securities the check leaves out: company name, and a key of `reasons`. */
  others: Record<string, [string, string]>;
  reasons: Record<string, string>;
}

export interface Prices {
  sessions: string[];
  closes: Record<string, (number | null)[]>;
}

export interface Match {
  ticker: string;
  company: string;
}

export type Found =
  | { kind: "stock"; ticker: string; stock: Stock }
  | { kind: "other"; ticker: string; company: string; reason: string }
  | { kind: "matches"; typed: string; matches: Match[] }
  | { kind: "unknown"; typed: string };

export async function load<T>(name: "ratings" | "prices"): Promise<T> {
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
  const stock = Object.hasOwn(ratings.stocks, ticker) ? ratings.stocks[ticker] : undefined;
  if (stock) return { kind: "stock", ticker, stock: { ...stock, company: plain(stock.company) } };
  const other = Object.hasOwn(ratings.others, ticker) ? ratings.others[ticker] : undefined;
  if (other)
    return { kind: "other", ticker, company: plain(other[0]), reason: ratings.reasons[other[1]] ?? "" };
  const matches = suggest(ratings, typed);
  return matches.length ? { kind: "matches", typed: ticker, matches } : { kind: "unknown", typed: ticker };
}

/** A share of past days as a count out of 100, never rounded to certainty. */
export const outOf100 = (share: number) => Math.min(99, Math.max(1, Math.round(share * 100)));

/** Dates are sessions, not moments, so the reader's time zone must not shift them. */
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

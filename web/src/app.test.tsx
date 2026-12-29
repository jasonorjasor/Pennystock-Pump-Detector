import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import demoPrices from "../demo/prices.json";
import demo from "../demo/ratings.json";
import demoTrades from "../demo/trades.json";
import { App } from "./App";
import { find, outOf100, type Prices, type Ratings, suggest, type Trades } from "./data";

const ratings: Ratings = {
  session: "2026-12-22",
  usual: 0.2056,
  rated: 3,
  dear: { usual: 0.0909, days: 405559, stocks: 2686, first: "2025-07-01", last: "2026-12-08" },
  sudden: {
    first: "2025-07-01",
    last: "2026-10-30",
    low: { usual: 0.3319, days: 41169, stocks: 1446 },
    dear: { usual: 0.2192, days: 11038, stocks: 782 },
  },
  doubling: {
    stocks: 222,
    fewest: 208,
    before: 8,
    hold: 10,
    // Half price, doubled on day 8, then down a quarter ten days later.
    path: [
      0.52, 0.5, 0.49, 0.48, 0.47, 0.46, 0.6, 0.8, 1, 0.95, 0.9, 0.88, 0.86, 0.84, 0.82, 0.8, 0.78, 0.76,
      0.75, 0.7,
    ],
    lower: 0.7477,
    buys: 5,
    runs_lost: 0.829,
  },
  past: { days: 272034, stocks: 1954, first: "2025-07-01", last: "2026-12-08" },
  riskiest: ["PUMP"],
  filings_through: "2026-12-21",
  reports_through: "2026-09-30",
  halts: {
    checked: "2026-12-22T22:05+00:00",
    stopped: {
      STUCK: { since: "2026-12-14", why: "the SEC suspended trading in it" },
      AAPL: { since: "2026-12-22", why: "trading in it was stopped until the company releases news" },
    },
  },
  stocks: {
    PUMP: {
      company: "Pump Labs, Inc. - Class A Common Stock",
      state: "checked",
      level: "Very high risk",
      session: "2026-12-22",
      missing: ["2026-12-23"],
      message: "",
      fell: 0.68,
      higher: 0.24,
      signs: [
        { text: "Already up 120% in six trading days", fell: 0.7116, usual: 0.2056, pitch: true },
        {
          text: "The exchange lists it as not meeting its rules",
          fell: 0.4967,
          usual: 0.2922,
          against: "other stocks in the same months",
        },
      ],
    },
    CALM: {
      company: "Calm Water Corp. - Common Stock",
      state: "checked",
      level: "No warning signs found",
      session: "2026-12-22",
      message: "",
      fell: 0.0692,
      higher: 0.4484,
      signs: [],
    },
    FILER: {
      company: "Filer Holdings - Common Stock",
      state: "checked",
      level: "Raised risk",
      session: "2026-12-22",
      message: "",
      fell: 0.2481,
      higher: 0.3404,
      cik: 1234567,
      year: true,
      similar_past: 1,
      signs: [
        "Filed to put more shares up for sale (November 9)",
        "Told the SEC a financial report would be late (November 16)",
      ].map((text) => ({
        text,
        fell: 0.2965,
        usual: 0.1279,
        against: "other stocks whose price looked calm",
        note: "Signs from its past and its filings mark a riskier kind of stock, not a fall about to happen.",
      })),
    },
    STUCK: {
      company: "Stuck Holdings Ltd - Ordinary Shares",
      state: "old_prices",
      session: "2026-12-14",
      message: "The last complete prices for STUCK are from 2026-12-14. It may be halted or delisted.",
      signs: [],
    },
    BARE: {
      company: "Bare Corp.",
      state: "checked",
      level: "High risk",
      session: "2026-12-22",
      message: "Its strongest sign was followed by a sharp fall 49% of the time.",
      signs: [{ text: "Wild price swings, around 20% a day", fell: 0.4915, usual: 0.2056 }],
    },
    FRESH: {
      company: "Fresh Holdings - Ordinary Shares",
      state: "checked",
      level: "Some warning signs",
      session: "2026-12-22",
      message: "",
      fell: 0.1946,
      higher: 0.42,
      cik: 7,
      year: true,
      similar_past: 1,
      dear: true,
      caution: "This is a new stock.",
      signs: [{ text: "Only started trading in September 2026", fell: 0.127, usual: 0.068 }],
    },
    WOKE: {
      company: "Woken Corp. - Common Stock",
      state: "checked",
      level: "High risk",
      session: "2026-12-22",
      message: "",
      fell: 0.407,
      higher: 0.36,
      cik: 7,
      sudden: true,
      jumped: true,
      signs: [
        { text: "Jumped 147% in one day", fell: 0.6095, usual: 0.3319, pitch: true },
        { text: "Lost 97% of its value in a year" },
      ],
    },
    THIN: {
      company: "Thin Corp.",
      state: "not_covered",
      session: "2026-12-22",
      message: "THIN trades less than $250,000 on a typical day.",
      signs: [{ text: "Jumped 60% in one day", fell: 0.56, usual: 0.2056 }],
    },
  },
  others: { AAPL: ["Apple Inc. - Common Stock", "price"] },
  reasons: { price: "costs more than this check covers." },
};
const prices: Prices = {
  sessions: ["2026-11-30", "2026-12-01", "2026-12-22"],
  closes: { PUMP: [1, null, 2.2], CALM: [3, 3, 3], FILER: [4, 2, 1] },
};
const trade = (ticker: string, last: number) => ({
  ticker,
  session: "2026-03-11",
  path: [null, 0.4, 0.5, 1, 0.9, last],
});
const trades: Trades = { before: 3, trades: [trade("AAA", 0.6), trade("BBB", 0.6)] };

const answer = (files: Record<string, unknown>) =>
  vi.stubGlobal("fetch", async (address: string) => {
    const file = files[address];
    return { ok: file !== undefined, status: file ? 200 : 404, json: async () => file };
  });

beforeEach(() => {
  window.history.replaceState(null, "", "/");
  answer({ "data/ratings.json": ratings, "data/prices.json": prices, "data/trades.json": trades });
  vi.stubGlobal("scrollTo", () => undefined);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function search(typed: string) {
  render(<App />);
  await screen.findByText(/Just went up, and riskiest/);
  await userEvent.type(screen.getByLabelText("What did they tell you to buy?"), `${typed}{Enter}`);
}

test("a quiet stock that got busy is compared with others like it, and untested signs get no number", async () => {
  await search("WOKE");
  await screen.findByRole("heading", { level: 1, name: "41 of 100 stocks like WOKE soon fell sharply." });
  screen.getByText(/For quiet penny stocks that suddenly got busy overall it is 33 of 100/);
  screen.getByText(/normally trades less than \$250,000 a day, but not on Tuesday, December 22/);
  screen.getByText(/and jumped 20% or more/);
  const untested = screen.getByRole("heading", { name: "Also true, but not tested on days like this" });
  const list = within(untested.parentElement as HTMLElement).getByRole("list");
  expect(list.textContent).toBe("Lost 97% of its value in a year");
  expect(document.body.textContent).not.toContain("NaN");
  screen.getByText(/Its past, SEC filings and reports did not change this rating/);
});

test("a risky stock shows its rating, the comparison and each sign's own record", async () => {
  await search("$pump");
  const heading = await screen.findByRole("heading", {
    level: 1,
    name: "68 of 100 stocks like PUMP soon fell sharply.",
  });
  expect(document.activeElement).toBe(heading);
  expect(window.location.search).toBe("?stock=PUMP");
  expect(document.title).toBe("PUMP: Very high risk");
  expect(document.querySelector(".company")?.textContent).toBe("Pump Labs, Inc.");
  screen.getByText("Very high risk.");
  screen.getByText(
    /For penny stocks overall it is 21 of 100\. Ten trading days later, 24 of 100 were higher/,
  );
  screen.getByText(/through Tuesday, December 22\. Later prices were missing or incomplete \(December 23\)/);
  // The rise is what a promoter would show, so it is kept apart from what they would not mention.
  const told = screen.getByRole("heading", { name: "What they'll tell you" }).parentElement as HTMLElement;
  within(told).getByRole("heading", { name: "Already up 120% in six trading days" });
  expect(told.textContent).toContain("71 of 100 fell sharply after this. The usual is 21.");
  const left = screen.getByRole("heading", { name: "What they'll leave out" }).parentElement as HTMLElement;
  expect(within(left).getAllByRole("listitem")).toHaveLength(1);
  expect(left.textContent).toContain(
    "50 of 100 fell sharply after this, against 29 for other stocks in the same months.",
  );
});

test("the first screen shows what followed a doubling, and makes way for a stock", async () => {
  render(<App />);
  screen.getByRole("heading", { level: 1, name: "You are not early." });
  await screen.findByText(/usual path of 222 real penny stocks that doubled in six days/);
  const notes = [...document.querySelectorAll(".home .note text")].map((note) =>
    [...note.querySelectorAll("tspan")].map((line) => line.textContent).join(" "),
  );
  expect(notes).toEqual(["you hear about it here", "two weeks later, down 25%", "nobody texts you here"]);
  screen.getByText(/ten trading days later, 75 of 100 were lower/);
  // The Reddit numbers belong to the front page, with their limits and their source.
  screen.getByRole("heading", { name: "Reddit mostly shows up with the jump." });
  screen.getByText(/r\/pennystocks is not included/);
  expect(screen.getByRole("link", { name: "Kevin Quiring" }).getAttribute("href")).toContain(
    "zenodo.22262036",
  );
  await userEvent.click(screen.getByRole("button", { name: "PUMP" }));
  await screen.findByText(/68 of 100 stocks like PUMP/);
  expect(screen.queryByText(/usual path of 222/)).toBeNull();
  expect(screen.queryByText("Your trades")).toBeNull();
  expect(screen.queryByText(/831 times/)).toBeNull();
  expect(screen.getByRole("link", { name: "You are not early" }).getAttribute("href")).toBe("./");
});

test("pretend trades add up, and walking away ends them", async () => {
  render(<App />);
  await userEvent.click(await screen.findByRole("button", { name: "Buy $500" }));
  const game = document.querySelector(".game") as HTMLElement;
  expect(game.querySelector("h2")?.textContent).toBe("−$200");
  within(game).getByText(/doubled in March 2026\. Two weeks later your \$500 was \$300\./);
  within(game).getByText("$500 in, $300 left");
  expect(within(document.querySelector(".game") as HTMLElement).getByRole("status").textContent).toMatch(
    /^(AAA|BBB) went down 40%\. \$500 in, \$300 left\.$/,
  );
  expect(game.querySelectorAll(".after")).toHaveLength(1);
  // The stocks go round again when they run out.
  for (let i = 0; i < 4; i++) await userEvent.click(screen.getByRole("button", { name: "Win it back" }));
  expect(game.querySelector("h2")?.textContent).toBe("−$1,000");
  within(game).getByText(/After 5 buys, 83 of 100 runs had lost money/);
  await userEvent.click(screen.getByRole("button", { name: "Walk away" }));
  within(game).getByText("You stopped with $1,500 of your $2,500. Not pressing the button was free.");
  await userEvent.click(screen.getByRole("button", { name: "Check a real one" }));
  expect(document.activeElement).toBe(screen.getByLabelText("What did they tell you to buy?"));
  await userEvent.click(screen.getByRole("button", { name: "Start again" }));
  within(game).getByText(/This one just doubled\. Buy it\?/);
  expect(game.querySelectorAll("li, .after")).toHaveLength(0);
});

test("a winning trade is shown as one, and never as advice", async () => {
  answer({ "data/ratings.json": ratings, "data/trades.json": { before: 3, trades: [trade("WIN", 1.7)] } });
  render(<App />);
  await userEvent.click(await screen.findByRole("button", { name: "Buy $500" }));
  const game = document.querySelector(".game") as HTMLElement;
  expect(game.querySelector("h2")?.textContent).toBe("+$350");
  within(game).getByText(/the one you'd tell your friends about/);
  screen.getByRole("button", { name: "Buy another" });
  expect(within(game).getByRole("listitem").textContent).toContain("March 2026, up 70%");
});

test("without the trades, which stay on one computer, the page simply has no game", async () => {
  answer({ "data/ratings.json": ratings });
  render(<App />);
  await screen.findByText(/usual path of 222/);
  expect(document.querySelector(".game")).toBeNull();
  screen.getByRole("heading", { name: "Send this back to whoever told you" });
});

test("the questions can be copied, and a refusal is not called a success", async () => {
  const write = vi.fn().mockRejectedValueOnce(new Error("blocked")).mockResolvedValueOnce(undefined);
  vi.stubGlobal("navigator", { clipboard: { writeText: write } });
  render(<App />);
  const button = screen.getByRole("button", { name: "Copy the questions" });
  fireEvent.click(button);
  await waitFor(() => expect(write).toHaveBeenCalledTimes(1));
  expect(button.textContent).toBe("Copy the questions");
  fireEvent.click(button);
  await screen.findByRole("button", { name: "Copied" });
  expect(write.mock.calls[1]?.[0]).toContain("Are you selling while I'm buying?");
});

test("a long list of signs shrinks after the third, and hides none", async () => {
  const signs = [6, 5, 4, 3, 2].map((n) => ({ text: `Sign ${n}`, fell: n / 10, usual: 0.2056 }));
  const many = { ...ratings.stocks.CALM, level: "High risk", signs };
  answer({
    "data/ratings.json": { ...ratings, stocks: { MANY: many, FOUR: { ...many, signs: signs.slice(1) } } },
  });
  await search("MANY");
  const also = (await screen.findByRole("heading", { name: /^Also, with how often/ })).parentElement;
  expect(
    within(also as HTMLElement)
      .getAllByRole("listitem")
      .map((item) => item.textContent),
  ).toEqual(["Sign 330 of 100, against 21", "Sign 220 of 100, against 21"]);
  for (const n of [6, 5, 4]) screen.getByRole("heading", { name: `Sign ${n}` });
  await userEvent.clear(screen.getByLabelText("Check another"));
  await userEvent.type(screen.getByLabelText("Check another"), "FOUR{Enter}");
  await screen.findByRole("heading", { name: "Sign 2" });
  expect(screen.queryByRole("heading", { name: /^Also/ })).toBeNull();
});

test("how the tip arrived gets an answer, and never changes the rating", async () => {
  await search("$pump");
  const heading = (await screen.findByRole("heading", { level: 1 })).textContent;
  const heard = within(document.querySelector(".heard") as HTMLElement);
  // The warning that matters most needs no click.
  heard.getByText(/want a screenshot of your trade/);
  await userEvent.click(heard.getByRole("button", { name: "A group chat" }));
  heard.getByText(/how the scam usually runs/);
  await userEvent.click(heard.getByRole("button", { name: "A friend" }));
  heard.getByText(/Ask where they heard it/);
  heard.getByText(/want a screenshot of your trade/);
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(heading);
});

test("the published page asks before showing an outside chart, and warns when it is old", async () => {
  vi.spyOn(Date, "now").mockReturnValue(Date.parse("2027-01-10T12:00:00Z"));
  answer({
    "data/ratings.json": { ...ratings, online: true, session: "2026-12-22", exchanges: { PUMP: "NASDAQ" } },
    "data/trades.json": demoTrades,
  });
  await search("$pump");
  const button = await screen.findByRole("button", { name: "Show the price chart" });
  expect(document.querySelector('script[src*="tradingview"]')).toBeNull();
  await userEvent.click(button);
  const script = document.querySelector('script[src*="tradingview"]') as HTMLScriptElement;
  expect(JSON.parse(script.text).symbols).toEqual([["NASDAQ:PUMP|3M"]]);
  expect(screen.getByRole("link", { name: "TradingView" }).getAttribute("href")).toContain("NASDAQ-PUMP");
  screen.getByText(/These ratings are 18 days old/);
});

test("the age warning starts right after five days", async () => {
  // The market closed early that day, at 18:00 UTC.
  for (const [now, old] of [
    ["2026-12-28T14:00:00Z", false],
    ["2026-12-29T16:00:00Z", false],
    ["2026-12-29T18:01:00Z", true],
  ] as const) {
    vi.spyOn(Date, "now").mockReturnValue(Date.parse(now));
    answer({ "data/ratings.json": { ...ratings, demo: undefined, session: "2026-12-24" } });
    const { unmount } = render(<App />);
    await screen.findByText(/stocks rated/);
    expect(Boolean(screen.queryByText(/These ratings are 5 days old/)), now).toBe(old);
    unmount();
  }
});

test("a filing is counted, dated, explained once and linked", async () => {
  await search("FILER");
  await screen.findByText(/That counts only stocks that also had a warning in their past or filings/);
  screen.getByRole("heading", { name: "What stands out" });
  expect(
    document
      .querySelector(".signs")
      ?.textContent?.match(
        /30 of 100 fell sharply after this, against 13 for other stocks whose price looked calm/g,
      ),
  ).toHaveLength(2);
  expect(screen.getAllByText(/not a fall about to happen/)).toHaveLength(1);
  screen.getByText(/Uses SEC filings through Monday, December 21\./);
  const link = screen.getByRole("link", { name: "Read its SEC filings" });
  expect(link.getAttribute("href")).toBe("https://www.sec.gov/edgar/browse/?CIK=1234567");
});

test("filings that were not checked are never passed over in silence", async () => {
  await search("CALM");
  await screen.findByText(/Its SEC filings were not checked\./);
  expect(screen.queryByRole("link", { name: "Read its SEC filings" })).toBeNull();
  screen.getByText(/Its past year was not checked\./);
  screen.getByText(/There are no recent numbers for its cash or share count\./);
  expect(screen.queryByText(/nothing in its/)).toBeNull();
});

test("what was looked at is named when nothing was found", async () => {
  const calm = { ...ratings.stocks.CALM, year: true };
  answer({ "data/ratings.json": { ...ratings, stocks: { CALM: calm } } });
  await search("CALM");
  await screen.findByText(/ordinary, and nothing in its past year matches what this check looks for\./);
  cleanup();
  window.history.replaceState(null, "", "/");
  answer({
    "data/ratings.json": {
      ...ratings,
      stocks: { CALM: { ...calm, cik: 7, reported: true, similar_past: 2 } },
    },
  });
  await search("CALM");
  await screen.findByText(/nothing in its past year or recent filings or latest report matches/);
  screen.getByText(/share counts come from reports filed through September 30\./);
  screen.getByText(/also had two or more warnings in their past or filings/);
});

test("a stock nobody can sell says so before anything else", async () => {
  await search("STUCK");
  await screen.findByRole("heading", { level: 1, name: "Trading in STUCK is stopped." });
  screen.getByText("On December 14, the SEC suspended trading in it.");
  screen.getByText(/nobody who owns it can sell it on an exchange\. This was still true on December 22/);
  expect(document.title).toBe("STUCK: trading is stopped");
  expect(screen.queryByText(/may be halted/)).toBeNull();
  cleanup();
  // The same for a rated stock, whose rating stays, and for one this check does not cover.
  window.history.replaceState(null, "", "/");
  const stopped = { PUMP: { since: "2026-12-22", why: "the exchange stopped trading in it" } };
  const message = "Stocks that looked like PUMP fell sharply 68% of the time.";
  answer({
    "data/ratings.json": {
      ...ratings,
      halts: { checked: "2026-12-22T22:05+00:00", stopped },
      stocks: { PUMP: { ...ratings.stocks.PUMP, message } },
    },
  });
  await search("PUMP");
  await screen.findByRole("heading", { level: 1, name: "Trading in PUMP is stopped." });
  screen.getByText(message);
  cleanup();
  answer({ "data/ratings.json": ratings });
  window.history.replaceState(null, "", "/?stock=AAPL");
  render(<App />);
  await screen.findByRole("heading", { level: 1, name: "Trading in AAPL is stopped." });
  expect(document.title).toBe("AAPL: trading is stopped");
  // The stop comes first, then why there is no rating.
  const words = document.querySelector("main")?.textContent ?? "";
  expect(words.indexOf("On December 22, trading in it was stopped")).toBeGreaterThan(0);
  expect(words.indexOf("AAPL costs more")).toBeGreaterThan(words.indexOf("On December 22, trading"));
});

test("a list of stopped stocks that could not be read is not taken for an empty one", async () => {
  await search("CALM");
  await screen.findByText(/Uses prices through/);
  expect(screen.queryByText(/trading is stopped was not checked/)).toBeNull();
  cleanup();
  window.history.replaceState(null, "", "/");
  answer({ "data/ratings.json": { ...ratings, halts: null } });
  await search("CALM");
  await screen.findByText(/Whether trading is stopped was not checked\./);
});

test("the line can be read with the keyboard and skips missing days", async () => {
  await search("PUMP");
  const chart = await screen.findByRole("slider");
  expect(chart.getAttribute("aria-valuetext")).toBe("$2.20 at the close on Tuesday, December 22");
  screen.getByText("Three months of closing prices. Last: $2.20 at the close on Tuesday, December 22.");
  chart.focus();
  await userEvent.keyboard("{ArrowLeft}{ArrowLeft}{ArrowLeft}");
  expect(chart.getAttribute("aria-valuetext")).toBe("$1.00 at the close on Monday, November 30");
  screen.getByText("$1.00 at the close on Monday, November 30");
});

test("the pen says what the top would have cost, and marks the part a promoter shows", async () => {
  const pen = () => [...document.querySelectorAll(".result tspan")].map((line) => line.textContent).join(" ");
  await search("FILER");
  await screen.findByRole("slider");
  expect(pen()).toBe("$500 here is $125 now");
  cleanup();
  window.history.replaceState(null, "", "/");
  await search("PUMP");
  await screen.findByRole("slider");
  expect(pen()).toBe("“Already up 120% in six trading days” is this bit");
  cleanup();
  window.history.replaceState(null, "", "/");
  await search("CALM");
  await screen.findByRole("slider");
  expect(pen()).toBe("");
});

test("a chart with merged shares says its older prices were adjusted", async () => {
  const adjusted = { ...ratings.stocks.PUMP, merged: true };
  answer({
    "data/ratings.json": { ...ratings, stocks: { ...ratings.stocks, PUMP: adjusted } },
    "data/prices.json": prices,
  });
  await search("PUMP");
  await screen.findByText(/adjusted for a reverse split/);
  cleanup();
  window.history.replaceState(null, "", "/");
  await search("CALM");
  await screen.findByRole("slider");
  expect(screen.queryByText(/adjusted for a reverse split/)).toBeNull();
});

test("finding nothing is never presented as safe", async () => {
  await search("CALM");
  await screen.findByRole("heading", { level: 1, name: "Nothing stands out about CALM." });
  screen.getByText("That is not a green light.");
  screen.getByText(/7 of 100 stocks like it still fell sharply, against 21 for penny stocks overall/);
  screen.getByText(/only means the recent price and volume look ordinary/);
});

test("without the model, the sentence about the strongest sign stands alone", async () => {
  await search("BARE");
  await screen.findByRole("heading", { level: 1, name: "BARE is high risk." });
  screen.getByText(/strongest sign was followed/);
});

test("stocks outside the tested range get facts but no rating", async () => {
  await search("THIN");
  await screen.findByRole("heading", { level: 1, name: "We can't rate THIN." });
  screen.getByText(/trades less than \$250,000/);
  screen.getByText("Jumped 60% in one day");
  expect(screen.queryByText(/risk\./)).toBeNull();
  expect(screen.queryByText(/fell sharply after this/)).toBeNull();
  cleanup();
  window.history.replaceState(null, "", "/?stock=aapl");
  render(<App />);
  await screen.findByText("AAPL costs more than this check covers.");
});

test("a company name leads to its ticker, and an unknown one to a warning", async () => {
  await search("calm water");
  const list = (await screen.findByText("Did you mean one of these?")).nextElementSibling as HTMLElement;
  await userEvent.click(within(list).getByRole("button", { name: /CALM/ }));
  await screen.findByText("That is not a green light.");
  cleanup();
  window.history.replaceState(null, "", "/");
  await search("ZZZZ");
  await screen.findByText(/over the counter, where many pump-and-dump schemes happen/);
});

test("the back button returns to the stock before", async () => {
  await search("PUMP");
  await userEvent.click(screen.getByRole("button", { name: "PUMP" }));
  const box = screen.getByLabelText("Check another");
  await userEvent.clear(box);
  await userEvent.type(box, "CALM{Enter}");
  await screen.findByRole("heading", { level: 1, name: /CALM/ });
  window.history.replaceState(null, "", "/?stock=PUMP");
  window.dispatchEvent(new PopStateEvent("popstate"));
  await screen.findByRole("heading", { level: 1, name: /PUMP/ });
});

test("problems are said plainly: no ratings, and no chart", async () => {
  answer({});
  render(<App />);
  expect((await screen.findByRole("alert")).textContent).toContain("could not be loaded");
  cleanup();
  answer({ "data/ratings.json": ratings });
  await search("PUMP");
  await screen.findByText("Very high risk.");
  expect(screen.queryByRole("slider")).toBeNull();
});

test("the example data shows every made-up company and says so", async () => {
  answer({ "data/ratings.json": demo, "data/prices.json": demoPrices, "data/trades.json": demoTrades });
  for (const ticker of [...Object.keys(demo.stocks), ...Object.keys(demo.others)]) {
    render(<App />);
    await screen.findByText(/It's a made-up stock/);
    await userEvent.type(screen.getByLabelText("What did they tell you to buy?"), `${ticker}{Enter}`);
    await screen.findByRole("heading", { level: 1, name: new RegExp(ticker) });
    expect(document.querySelector(".company")?.textContent).toMatch(/^Example /);
    screen.getByText(/These companies are made up/);
    cleanup();
    window.history.replaceState(null, "", "/");
  }
});

test("matching and rounding", () => {
  expect(find(ratings, "constructor").kind).toBe("unknown");
  expect(suggest(ratings, "p").map((m) => m.ticker)).toEqual(["PUMP"]);
  expect(suggest(ratings, "  ")).toEqual([]);
  expect([0, 0.0692, 0.999].map(outOf100)).toEqual([1, 7, 99]);
});

test("a new stock's low count never leads, and is compared with stocks at its own price", async () => {
  window.history.replaceState(null, "", "/?stock=FRESH");
  render(<App />);
  await screen.findByRole("heading", { level: 1, name: "FRESH is new, so be extra careful." });
  const page = document.body.textContent ?? "";
  expect(page).toContain("This is a new stock.");
  expect(page).toContain("19 of 100 stocks like it soon fell sharply, against 9 for stocks from $5 to $20");
  expect(page).toContain("filings and reports were not used");
  expect(page).not.toContain("For penny stocks overall");
  expect(page).not.toContain("green light");
});

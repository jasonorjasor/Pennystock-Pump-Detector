import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import demoPrices from "../demo/prices.json";
import demo from "../demo/ratings.json";
import { App } from "./App";
import { find, outOf100, type Prices, type Ratings, suggest } from "./data";
import { PriceChart } from "./PriceChart";

const ratings: Ratings = {
  session: "2026-12-22",
  usual: 0.2056,
  rated: 3,
  doubled: 0.7116,
  past: { days: 272034, stocks: 1954, first: "2025-07-01", last: "2026-12-08" },
  riskiest: ["PUMP"],
  filings_through: "2026-12-21",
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
        { text: "Already up 120% in six trading days", fell: 0.7116, usual: 0.2056 },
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
      similar_filing: true,
      signs: [
        "Filed to put more shares up for sale (November 9)",
        "Told the SEC a financial report would be late (November 16)",
      ].map((text) => ({
        text,
        fell: 0.2965,
        usual: 0.1279,
        against: "other stocks whose price looked calm",
        note: "This marks a riskier kind of company, not a fall about to happen.",
      })),
    },
    BARE: {
      company: "Bare Corp.",
      state: "checked",
      level: "High risk",
      session: "2026-12-22",
      message: "Its strongest sign was followed by a sharp fall 49% of the time.",
      signs: [{ text: "Wild price swings, around 20% a day", fell: 0.4915, usual: 0.2056 }],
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
  closes: { PUMP: [1, null, 2.2], CALM: [3, 3, 3] },
};

const answer = (files: Record<string, unknown>) =>
  vi.stubGlobal("fetch", async (address: string) => {
    const file = files[address];
    return { ok: file !== undefined, status: file ? 200 : 404, json: async () => file };
  });

beforeEach(() => {
  window.history.replaceState(null, "", "/");
  answer({ "data/ratings.json": ratings, "data/prices.json": prices });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function search(typed: string) {
  render(<App />);
  await screen.findByText("Highest risk at the last close");
  await userEvent.type(screen.getByLabelText("Ticker or company name"), `${typed}{Enter}`);
}

test("a risky stock shows its rating, the comparison and each sign's own record", async () => {
  await search("$pump");
  const heading = await screen.findByRole("heading", { name: "PUMP Pump Labs, Inc." });
  expect(document.activeElement).toBe(heading);
  expect(window.location.search).toBe("?stock=PUMP");
  expect(document.title).toBe("PUMP: Very high risk");
  screen.getByText("68 of 100");
  screen.getByText("21 of 100");
  screen.getByText(/71 of 100 fell sharply after this, against 21 for penny stocks overall/);
  screen.getByText(/50 of 100 fell sharply after this, against 29 for other stocks in the same months/);
  screen.getByText(/through Tuesday, December 22\. Later prices were missing or incomplete \(December 23\)/);
  const folders = [...document.querySelectorAll(".leaf")].map((leaf) => [
    leaf.querySelectorAll(".held").length,
    leaf.querySelectorAll(".fell").length,
    leaf.querySelectorAll(".drop").length,
  ]);
  expect(folders).toEqual([
    [32, 68, 68],
    [79, 21, 21],
  ]);
});

test("the first screen shows what followed a doubling, and makes way for a stock", async () => {
  render(<App />);
  const doubled = await screen.findByText(/penny stocks that had just doubled in six days soon fell sharply/);
  within(doubled).getByText("71 of 100");
  expect(document.querySelectorAll(".leaf .fell")).toHaveLength(71);
  expect(document.querySelectorAll(".leaf .held")).toHaveLength(29);
  expect(screen.queryByRole("link", { name: "Check a penny stock before you buy" })).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "PUMP" }));
  await screen.findByText("68 of 100");
  expect(screen.queryByText(/had just doubled in six days soon/)).toBeNull();
  const home = screen.getByRole("link", { name: "Check a penny stock before you buy" });
  expect(home.getAttribute("href")).toBe("./");
});

test("a filing is counted, dated, explained once and linked", async () => {
  await search("FILER");
  await screen.findByText(/stocks that looked like FILER and had a filing like this fell sharply/);
  expect(
    screen.getAllByText(/30 of 100 .* against 13 for other stocks whose price looked calm/),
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
  expect(screen.queryByText(/no recent filing/)).toBeNull();
});

test("the chart can be read with the keyboard and skips missing days", async () => {
  await search("PUMP");
  const chart = await screen.findByRole("slider");
  expect(chart.getAttribute("aria-valuetext")).toBe("$2.20 on Tuesday, December 22");
  chart.focus();
  await userEvent.keyboard("{ArrowLeft}{ArrowLeft}{ArrowLeft}");
  expect(chart.getAttribute("aria-valuetext")).toBe("$1.00 on Monday, November 30");
});

test("price labels always fit and are never rounded", () => {
  const shown = (highest: number) => {
    const { container } = render(
      <PriceChart ticker="X" sessions={["2026-12-21", "2026-12-22"]} closes={[highest, highest / 2]} />,
    );
    // The month name is centred; the prices end where the plot begins.
    const found = [...container.querySelectorAll("text[text-anchor=end]")];
    for (const label of found)
      expect(Number(label.getAttribute("x"))).toBeGreaterThanOrEqual((label.textContent ?? "").length * 8);
    cleanup();
    return found.map((label) => label.textContent);
  };
  expect(shown(889794)).toEqual(["$0", "$250,000", "$500,000", "$750,000", "$1,000,000"]);
  expect(shown(1888)).toEqual(["$0", "$500", "$1,000", "$1,500", "$2,000"]);
  expect(shown(4.6)).toEqual(["$0", "$2.50", "$5.00"]);
  expect(shown(0.069)).toEqual(["$0", "$0.025", "$0.050", "$0.075"]);
  expect(shown(0.0081)).toEqual(["$0", "$0.0025", "$0.0050", "$0.0075", "$0.0100"]);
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
  await screen.findByText("No warning signs found");
  screen.getByText(/does not mean the stock is safe/);
  expect(document.querySelector(".verdict")?.className).toContain("neutral");
});

test("without the model, the sentence about the strongest sign stands alone", async () => {
  await search("BARE");
  await screen.findByText(/strongest sign was followed/);
  expect(document.querySelectorAll(".leaf")).toHaveLength(0);
});

test("stocks outside the tested range get facts but no rating", async () => {
  await search("THIN");
  await screen.findByText(/trades less than \$250,000/);
  screen.getByText("Jumped 60% in one day");
  expect(document.querySelector(".verdict")).toBeNull();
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
  await screen.findByText("No warning signs found");
  cleanup();
  await search("ZZZZ");
  await screen.findByText(/over the counter, where many pump-and-dump schemes happen/);
});

test("the back button returns to the stock before", async () => {
  await search("PUMP");
  await userEvent.click(screen.getByRole("button", { name: "PUMP" }));
  const box = screen.getByLabelText("Ticker or company name");
  await userEvent.clear(box);
  await userEvent.type(box, "CALM{Enter}");
  await screen.findByRole("heading", { name: /^CALM/ });
  window.history.replaceState(null, "", "/?stock=PUMP");
  window.dispatchEvent(new PopStateEvent("popstate"));
  await screen.findByRole("heading", { name: /^PUMP/ });
});

test("problems are said plainly: no ratings, and no chart", async () => {
  answer({});
  render(<App />);
  expect((await screen.findByRole("alert")).textContent).toContain("could not be loaded");
  cleanup();
  answer({ "data/ratings.json": ratings });
  await search("PUMP");
  await screen.findByText("Very high risk");
  expect(screen.queryByRole("slider")).toBeNull();
});

test("the example data shows every made-up company and says so", async () => {
  answer({ "data/ratings.json": demo, "data/prices.json": demoPrices });
  for (const ticker of [...Object.keys(demo.stocks), ...Object.keys(demo.others)]) {
    await search(ticker);
    await screen.findByRole("heading", { name: new RegExp(`^${ticker} Example`) });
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

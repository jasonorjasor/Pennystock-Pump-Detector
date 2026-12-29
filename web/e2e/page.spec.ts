import AxeBuilder from "@axe-core/playwright";
import { test as base, expect, type Page } from "@playwright/test";

/** Every test also fails on a script error, a missing file, or a request to any other site. */
const test = base.extend<{ allowed: { site?: string }; quiet: undefined }>({
  // biome-ignore lint/correctness/noEmptyPattern: Playwright reads the pattern.
  allowed: async ({}, use) => use({}),
  quiet: [
    async ({ page, baseURL, allowed }, use) => {
      const problems: string[] = [];
      page.on("pageerror", (error) => problems.push(error.message));
      page.on("console", (message) => message.type() === "error" && problems.push(message.text()));
      page.on("request", (request) => {
        const url = request.url();
        if (allowed.site && url.startsWith(allowed.site)) return;
        if (!url.startsWith(baseURL ?? "") && !url.startsWith("data:")) problems.push(`asked ${url}`);
      });
      await use(undefined);
      expect(problems).toEqual([]);
    },
    { auto: true },
  ],
});

/** The page clips what is too wide instead of scrolling, so the words themselves are measured. */
const cutOff = (page: Page) =>
  page.evaluate(() => {
    const words = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const found: string[] = [];
    while (words.nextNode()) {
      const text = words.currentNode;
      if (!text.textContent?.trim() || text.parentElement?.closest(".unseen, datalist, script, style"))
        continue;
      const range = document.createRange();
      range.selectNodeContents(text);
      const { left, right, width } = range.getBoundingClientRect();
      if (width && (left < -1 || right > document.documentElement.clientWidth + 1))
        found.push(text.textContent);
    }
    return found;
  });

/** Problems axe is sure of, and any text whose contrast it could not judge. */
const barriers = async (page: Page) => {
  const { violations } = await new AxeBuilder({ page }).analyze();
  // Axe does not judge text on top of a drawing, so the drawing is hidden for a second look.
  await page.addStyleTag({ content: "svg { display: none !important; }" });
  const contrast = await new AxeBuilder({ page }).withRules("color-contrast").analyze();
  return [...violations, ...contrast.violations, ...contrast.incomplete].map((problem) => [
    problem.id,
    problem.nodes.map((node) => `${node.target.join(" ")}: ${node.any[0]?.message}`),
  ]);
};

const SCREENS = {
  "the front page": ["/", "You are not early."],
  "a risky stock": ["/?stock=DEMOA", /of 100 stocks like DEMOA soon fell sharply/],
  "a stock with many signs": ["/?stock=DEMOC", /of 100 stocks like DEMOC soon fell sharply/],
  "a quiet stock": ["/?stock=DEMOB", "Nothing stands out about DEMOB."],
  "a stock with report signs": ["/?stock=DEMOF", /of 100 stocks like DEMOF soon fell sharply/],
  "a stopped stock": ["/?stock=DEMOG", "Trading in DEMOG is stopped."],
  "a new stock over $5": ["/?stock=DEMOH", "DEMOH is new, so be extra careful."],
  "a quiet stock that got busy": ["/?stock=DEMOI", /of 100 stocks like DEMOI soon fell sharply/],
  "a stock over $20": ["/?stock=DEMOE", "We can't rate DEMOE."],
  "an unknown name": ["/?stock=ZZZZ", "No ticker called “ZZZZ”"],
} as const;

for (const [name, [address, heading]] of Object.entries(SCREENS))
  test(`${name} opens, fits the screen, and can be used by everyone`, async ({ page }) => {
    await page.goto(address);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(heading);
    await page.getByText("How this works, and what it can't tell you").click();
    expect(await cutOff(page)).toEqual([]);
    // Black on yellow by day, yellow on black for people whose computer is set to dark.
    for (const colorScheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme });
      expect(await barriers(page), colorScheme).toEqual([]);
    }
  });

test("a search can be typed, shared by its address, and undone with the back button", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("What did they tell you to buy?").fill("$demoa");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\?stock=DEMOA$/);
  await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
  await expect(page).toHaveTitle("DEMOA: Very high risk");
  await page.goBack();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("You are not early.");
});

test("all three notes on the front page fit, and no arrow crosses another or runs through words", async ({
  page,
}) => {
  // Five tickers, as on a real day, take two lines on a phone and leave less room.
  await page.route("**/data/ratings.json", async (route) => {
    const response = await route.fetch();
    await route.fulfill({
      response,
      json: { ...(await response.json()), riskiest: ["DEMOA", "DEMOB", "DEMOC", "DEMOF", "DEMOH"] },
    });
  });
  for (const width of [360, 375, 390, 412, 430, 768, 1280]) {
    await page.setViewportSize({ width, height: 844 });
    await page.goto("/");
    await expect(page.locator(".home .note"), `${width} wide`).toHaveCount(3);
    const bad = await page.evaluate(() => {
      const notes = [...document.querySelectorAll(".home .note")];
      const points = notes.map((note) => {
        const arrow = note.querySelector("path") as SVGPathElement;
        const curve = document.createElementNS("http://www.w3.org/2000/svg", "path");
        // The curve alone, without the two strokes of its head.
        curve.setAttribute("d", `M${arrow.getAttribute("d")?.split("M")[1]}`);
        return Array.from({ length: 101 }, (_, i) =>
          curve.getPointAtLength((curve.getTotalLength() * i) / 100),
        );
      });
      const boxes = notes.map((note) => (note.querySelector("text") as SVGTextElement).getBBox());
      return points.flatMap((mine, a) =>
        points.flatMap((other, b) => {
          const words = boxes[b];
          const inside = ({ x, y }: DOMPoint) =>
            words && x > words.x && x < words.x + words.width && y > words.y && y < words.y + words.height;
          const meets = ({ x, y }: DOMPoint) => other.some((p) => Math.hypot(p.x - x, p.y - y) < 4);
          return a !== b && mine.some((at) => inside(at) || meets(at)) ? [`${a} and ${b}`] : [];
        }),
      );
    });
    expect(bad, `${width} wide`).toEqual([]);
  }
});

test("the chart can be read with the keyboard", async ({ page }) => {
  await page.goto("/?stock=DEMOA");
  const readout = page.locator(".readout");
  const before = await readout.textContent();
  await page.getByLabel(/Closing price of DEMOA/).focus();
  await page.keyboard.press("ArrowLeft");
  await expect(readout).not.toHaveText(before ?? "");
  await expect(readout).toHaveText(/^\$[\d.,]+ at the close on /);
});

test("the published page asks before it contacts TradingView", async ({ page, allowed }) => {
  let asked = 0;
  await page.route("https://s3.tradingview.com/**", (route) => {
    asked += 1;
    return route.fulfill({ contentType: "text/javascript", body: "" });
  });
  await page.route("**/data/ratings.json", async (route) => {
    const ratings = await (await route.fetch()).json();
    await route.fulfill({ json: { ...ratings, online: true, exchanges: { DEMOA: "NASDAQ" } } });
  });
  await page.goto("/?stock=DEMOA");
  const button = page.getByRole("button", { name: "Show the price chart" });
  await expect(button).toBeVisible();
  expect(asked).toBe(0);
  expect(await cutOff(page)).toEqual([]);
  expect(await barriers(page)).toEqual([]);
  // Only from here on may the page contact it.
  allowed.site = "https://s3.tradingview.com/";
  await button.click();
  await expect(page.getByRole("link", { name: "TradingView" })).toBeVisible();
  await expect.poll(() => asked).toBe(1);
  expect(await cutOff(page)).toEqual([]);
});

test("how the tip arrived can be answered by everyone", async ({ page }) => {
  await page.goto("/?stock=DEMOA");
  for (const way of ["A group chat", "An ad or a video"])
    await page.getByRole("button", { name: way }).click();
  await expect(page.getByText("stop if they")).toBeVisible();
  expect(await cutOff(page)).toEqual([]);
  expect(await barriers(page)).toEqual([]);
});

test("the game can be played and left", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Buy $500" }).click();
  await page.getByRole("button", { name: /Win it back|Buy another/ }).click();
  await expect(page.locator(".sum")).toHaveText(/^\$1,000 in, /);
  expect(await cutOff(page)).toEqual([]);
  await page.getByRole("button", { name: "Walk away" }).click();
  await page.getByRole("button", { name: "Check a real one" }).click();
  await expect(page.getByLabel("What did they tell you to buy?")).toBeFocused();
});

import { defineConfig } from "@playwright/test";

const port = 8611;

/** The built page in a real browser, served by the same Python command a visitor uses, with made-up companies. */
export default defineConfig({
  testDir: "e2e",
  forbidOnly: Boolean(process.env.CI),
  reporter: "list",
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    // For example BROWSER_CHANNEL=msedge, to use a browser this computer already has.
    channel: process.env.BROWSER_CHANNEL || undefined,
    contextOptions: { reducedMotion: "reduce" },
  },
  projects: [
    { name: "computer", use: { viewport: { width: 1280, height: 900 } } },
    { name: "phone", use: { viewport: { width: 360, height: 740 }, hasTouch: true, isMobile: true } },
  ],
  webServer: {
    command: `${process.env.PYTHON || "python"} observatory.py page --demo --no-open --port ${port}`,
    cwd: "..",
    url: `http://127.0.0.1:${port}/data/ratings.json`,
  },
});

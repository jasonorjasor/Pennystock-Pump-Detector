import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  // Relative paths, so the built page works from any folder of any host.
  base: "./",
  plugins: [react()],
  // While developing, the ratings come from `python observatory.py page`.
  server: { proxy: { "/data": "http://127.0.0.1:8600" } },
  test: { environment: "happy-dom", include: ["src/**/*.test.{ts,tsx}"] },
});

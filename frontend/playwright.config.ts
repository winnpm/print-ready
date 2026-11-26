import { defineConfig } from "@playwright/test";

// Run against the running stack (docker compose up), from the Playwright image:
//   docker run --rm --network printready_default -v "$PWD/frontend:/app" -w /app \
//     -e BASE_URL=http://frontend:3000 mcr.microsoft.com/playwright:v1.65.1-noble npx playwright test
export default defineConfig({
  testDir: "e2e",
  timeout: 120_000,
  expect: { timeout: 30_000 },
  outputDir: "e2e/results",
  use: {
    baseURL: process.env.BASE_URL ?? "http://localhost:3000",
    viewport: { width: 1440, height: 900 },
    acceptDownloads: true,
    launchOptions: { args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] },
  },
  reporter: [["list"]],
});

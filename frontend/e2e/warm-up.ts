import { test } from "@playwright/test";

const PAGES = ["/", "/login", "/register", "/dashboard", "/submit", "/library", "/quizzes", "/settings", "/quiz/x", "/videos/x"];

test("load every page once", async ({ page, context }) => {
  test.setTimeout(120_000);
  for (const path of PAGES) {
    // A made-up cookie gets past the redirect; the API then rejects it, which is fine here.
    if (path === "/dashboard") await context.addCookies([{ name: "ava_refresh", value: "x".repeat(43), url: "http://localhost:3100" }]);
    await page.goto(path).catch(() => undefined);
  }
});

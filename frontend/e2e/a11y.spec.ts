import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { registerAndOnboard, uniqueEmail } from "./helpers";

async function audit(page: Page) {
  // Let entrance animations settle so axe measures final colours, not mid-fade frames.
  await page.waitForTimeout(1200);
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  const serious = results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(
    serious.flatMap((v) => v.nodes.map((n) => `${page.url()} ${v.id}: ${n.target.join(" ")} — ${n.any[0]?.message ?? v.help}`)),
  ).toEqual([]);
}

for (const theme of ["dark", "light"] as const) {
  test(`public pages have no serious accessibility violations (${theme})`, async ({ page }) => {
    await page.addInitScript((t) => localStorage.setItem("finora-ui", JSON.stringify({ state: { theme: t, motionMode: "minimal" } })), theme);
    for (const path of ["/", "/login", "/register"]) {
      await page.goto(path);
      await page.waitForLoadState("networkidle");
      await audit(page);
    }
  });
}

test("authenticated pages have no serious accessibility violations", async ({ page }) => {
  await registerAndOnboard(page, uniqueEmail("a11y"));
  for (const path of ["/dashboard", "/settings", "/security", "/wallets", "/transactions", "/analytics", "/budgets", "/goals", "/voice", "/insights", "/agents", "/help"]) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    await audit(page);
  }
});

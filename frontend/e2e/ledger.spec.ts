import { expect, test, type Page } from "@playwright/test";
import { field, registerAndOnboard, uniqueEmail } from "./helpers";

const visible = (page: Page, name: string | RegExp) => page.getByRole("button", { name }).filter({ visible: true });

async function addWallet(page: Page, name: string, opening: string) {
  await page.goto("/wallets");
  await visible(page, "Add wallet").first().click();
  await field(page, "Name").fill(name);
  await field(page, "Opening balance").fill(opening);
  await page.getByRole("dialog").getByRole("button", { name: "Add wallet" }).click();
  await expect(page.getByText(name, { exact: true }).filter({ visible: true }).first()).toBeVisible();
}

test("wallet → transaction → balances, history and analytics", async ({ page }) => {
  await registerAndOnboard(page, uniqueEmail("ledger"));
  await addWallet(page, "Main bank", "10000");

  await page.goto("/transactions");
  await visible(page, "Add").first().click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel(/^Amount/).fill("250.50");
  await dialog.getByLabel("Description").fill("Groceries run");
  await dialog.getByRole("button", { name: "Save transaction" }).click();
  await expect(page.getByText("Groceries run").filter({ visible: true })).toBeVisible();
  await expect(page.getByText("-₹250.50").filter({ visible: true })).toBeVisible();

  // Balance reflects the expense exactly (10,000.00 − 250.50).
  await page.goto("/wallets");
  await expect(page.getByText("₹9,749.50").filter({ visible: true }).first()).toBeVisible();

  // Edit creates a revision.
  await page.goto("/transactions");
  await page.getByRole("button", { name: "Edit" }).filter({ visible: true }).first().click();
  await page.getByRole("dialog").getByLabel("Description").fill("Weekly groceries");
  await page.getByRole("dialog").getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("Weekly groceries").filter({ visible: true })).toBeVisible();
  await page.getByRole("button", { name: "History" }).filter({ visible: true }).first().click();
  await expect(page.getByRole("dialog").getByText("description")).toBeVisible();
  await page.keyboard.press("Escape");

  // Dashboard now shows real data, and analytics renders with a table view.
  await page.goto("/dashboard");
  await expect(page.getByText("Total balance across wallets").filter({ visible: true })).toBeVisible();
  await page.goto("/analytics");
  const card = page.getByRole("region", { name: "Spending by category" }).filter({ visible: true });
  await expect(card).toBeVisible();
  await card.getByRole("button", { name: "Show as table" }).click();
  await expect(card.getByRole("table")).toBeVisible();
});

test("typed voice entry is parsed for review and nothing is saved until confirmed", async ({ page }) => {
  await registerAndOnboard(page, uniqueEmail("voice"));
  await addWallet(page, "Cash box", "500");
  await page.goto("/voice");
  await page.getByLabel("What did you spend or earn?").filter({ visible: true }).fill("spent 120 on chai with cash today");
  await visible(page, "Understand").click();
  await expect(page.getByText("Not saved yet").filter({ visible: true })).toBeVisible();
  await expect(page.getByLabel("Amount").filter({ visible: true })).toHaveValue("120.00");
  await visible(page, "Save 1").click();
  await expect(page.getByText(/Saved 1 transaction/)).toBeVisible();
  await page.goto("/transactions");
  await expect(page.getByText("voice").filter({ visible: true }).first()).toBeVisible();
});

test("budget from the form shows progress", async ({ page }) => {
  await registerAndOnboard(page, uniqueEmail("budget"));
  await page.goto("/budgets");
  await visible(page, "New budget").click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name").fill("Food");
  await dialog.getByLabel(/Monthly limit/).fill("5000");
  await dialog.getByLabel("Categories").selectOption({ index: 0 });
  await dialog.getByRole("button", { name: "Create" }).click();
  await expect(page.getByText("Food", { exact: true }).filter({ visible: true })).toBeVisible();
  await expect(page.getByRole("progressbar", { name: "Food used" })).toBeVisible();
});

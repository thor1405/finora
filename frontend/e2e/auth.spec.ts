import { expect, test } from "@playwright/test";
import { field, PASSWORD, registerAndOnboard, totp, uniqueEmail } from "./helpers";

test("landing page presents the product and links to registration", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Speak.");
  await page.getByRole("link", { name: "Get started" }).first().click();
  await expect(page).toHaveURL(/\/register/);
});

test("protected routes redirect to login and preserve the destination", async ({ page }) => {
  await page.goto("/security");
  await expect(page).toHaveURL(/\/login\?next=%2Fsecurity/);
});

test("register → onboarding → dashboard shows only real data", async ({ page }) => {
  await registerAndOnboard(page, uniqueEmail("onboard"));
  await expect(page.getByRole("heading", { name: /Asha/ })).toBeVisible();
  // No invented balance: a new account shows an explicit empty state.
  await expect(page.getByText("No transactions yet", { exact: true }).filter({ visible: true })).toBeVisible();
  await expect(page.getByText(/never shows sample numbers/).filter({ visible: true })).toBeVisible();
});

test("sign out, rejected bad password, sign back in", async ({ page }) => {
  const email = uniqueEmail("login");
  await registerAndOnboard(page, email);
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login/);

  await field(page, "Email").fill(email);
  await field(page, "Password").fill("definitely the wrong one");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Email or password is incorrect" })).toBeVisible();

  await field(page, "Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
});

test("command palette opens with Ctrl+K and navigates", async ({ page }) => {
  await registerAndOnboard(page, uniqueEmail("palette"));
  await page.keyboard.press("Control+k");
  const input = page.getByPlaceholder("Search pages and actions…");
  await expect(input).toBeVisible();
  await input.fill("security");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/security/);
  await expect(page.getByRole("heading", { name: "Security centre" })).toBeVisible();
});

test("enable two-factor authentication, then sign-in requires a code", async ({ page }) => {
  const email = uniqueEmail("totp");
  await registerAndOnboard(page, email);
  await page.goto("/security");
  await page.getByRole("button", { name: /Set up two-factor/ }).click();
  const secret = (await page.locator("code").first().textContent())!.trim();
  await field(page, "Verification code").fill(totp(secret));
  await page.getByRole("button", { name: "Verify & enable" }).click();
  await expect(page.getByText("Save these codes somewhere safe")).toBeVisible();
  const recovery = await page.locator("ul.font-mono li").allTextContents();
  expect(recovery).toHaveLength(10);
  await page.getByRole("button", { name: "I've saved them" }).click();
  await expect(page.getByText("Enabled", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Sign out" }).click();
  await field(page, "Email").fill(email);
  await field(page, "Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Two-step verification" })).toBeVisible();
  // Use a recovery code (TOTP replay protection rejects the setup code's step).
  await page.getByRole("button", { name: "Use a recovery code" }).click();
  await field(page, "Recovery code").fill(recovery[0]);
  await page.getByRole("button", { name: "Verify and sign in" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
});

test("preferences persist across reloads", async ({ page }) => {
  await registerAndOnboard(page, uniqueEmail("prefs"));
  await page.goto("/settings");
  await field(page, "Base currency").selectOption("KWD");
  await expect(page.getByText("Preferences saved").first()).toBeVisible();
  await page.getByRole("radio", { name: "Light" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.reload();
  await expect(field(page, "Base currency")).toHaveValue("KWD");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
});

test("mobile navigation drawer @mobile", async ({ page }) => {
  await registerAndOnboard(page, uniqueEmail("mobile"));
  await page.getByRole("button", { name: "Open navigation" }).click();
  await page.getByRole("link", { name: "Settings" }).click();
  await expect(page).toHaveURL(/\/settings/);
  await expect(page.getByRole("button", { name: "Open navigation" })).toBeVisible();
});

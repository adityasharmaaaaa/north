import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

/** Automated accessibility pass (WCAG 2.1 A/AA rules) on every Phase 1 page, light and dark. */
async function signUp(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: /First time here/ }).click();
  await page.getByLabel("Email").fill(`a11y+${Date.now()}@example.com`);
  await page.getByLabel("Password").fill("correct-horse-battery");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
}

async function audit(page: Page, label: string) {
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  const serious = result.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(
    serious.map((v) => `${label}: ${v.id} — ${v.help} (${v.nodes.map((n) => n.target.join(" ")).join(", ")})`),
  ).toEqual([]);
}

test("login page", async ({ page }) => {
  await page.goto("/login");
  await audit(page, "login");
});

for (const scheme of ["light", "dark"] as const) {
  test(`app pages (${scheme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await signUp(page);
    for (const path of [
      "/dashboard",
      "/goals",
      "/goals/pilot",
      "/tasks",
      "/tasks?view=board",
      "/calendar",
      "/planner",
      "/settings",
    ]) {
      await page.goto(path);
      await page.waitForLoadState("networkidle");
      await audit(page, `${scheme} ${path}`);
    }

    // The dashboard with a plan waiting for review (the re-planning badge).
    await page.goto("/planner");
    await page.getByRole("button", { name: "Generate plan" }).click();
    await page.goto("/dashboard");
    await expect(page.getByRole("link", { name: /waiting for review/ })).toBeVisible();
    await audit(page, `${scheme} /dashboard with pending plan`);
  });
}

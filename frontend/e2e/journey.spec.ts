import { expect, test, type Page } from "@playwright/test";

const nav = (page: Page, name: string) => page.getByRole("navigation", { name: "Main" }).getByRole("link", { name });

/** Phase 1 exit journey (PLAN §8, M9): sign in → create goal → milestone → task → schedule
 * on calendar → complete session → see dashboard and goal progress update. */
test("goal to dashboard journey", async ({ page }) => {
  // Sign up (first-user bootstrap) — lands on the dashboard.
  await page.goto("/login");
  await page.getByRole("button", { name: /First time here/ }).click();
  await page.getByLabel("Name").fill("Asha");
  await page.getByLabel("Email").fill(`asha+${Date.now()}@example.com`);
  await page.getByLabel("Password").fill("correct-horse-battery");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await expect(page.getByRole("heading", { name: /Good (morning|afternoon|evening|night), Asha/ })).toBeVisible();

  // Goal.
  await nav(page, "GoalPilot").click();
  await page.getByRole("button", { name: "New goal" }).click();
  const goalDialog = page.getByRole("dialog", { name: "New goal" });
  await goalDialog.getByLabel("Goal", { exact: true }).fill("Run a 5K");
  await goalDialog.getByRole("button", { name: "Create goal" }).click();
  await expect(goalDialog).toBeHidden();
  await page.getByRole("link", { name: /Run a 5K/ }).click();
  await expect(page.getByRole("heading", { name: "Run a 5K" })).toBeVisible();

  // Milestone.
  await page.getByLabel("New milestone").fill("Base building");
  await page.getByRole("button", { name: "Add", exact: true }).first().click();
  await expect(page.getByText("Base building")).toBeVisible();

  // Task inside the milestone.
  await page.getByRole("button", { name: "Add task to Base building" }).click();
  const taskDialog = page.getByRole("dialog", { name: "New task" });
  await taskDialog.getByLabel("Title").fill("First 2K run");
  await taskDialog.getByLabel("Estimate (minutes)").fill("30");
  await taskDialog.getByRole("button", { name: "Create task" }).click();
  await expect(taskDialog).toBeHidden();
  await expect(page.getByRole("button", { name: /First 2K run/ })).toBeVisible();

  // Schedule it on the calendar from the task sheet.
  await page.getByRole("button", { name: /First 2K run/ }).click();
  const sheet = page.getByRole("dialog", { name: "First 2K run" });
  await sheet.getByRole("button", { name: "Schedule" }).click();
  const schedule = page.getByRole("dialog", { name: "Schedule a work session" });
  await schedule.getByLabel("Start").fill("09:00");
  await schedule.getByLabel("Minutes").fill("30");
  await schedule.getByRole("button", { name: "Add to calendar" }).click();
  await expect(schedule).toBeHidden();
  const session = sheet.getByRole("listitem").filter({ hasText: "09:00–09:30" });
  await expect(session).toContainText(/Planned|Needs review/);

  // Complete the session, then the task.
  await session.getByRole("button", { name: "Mark completed" }).click();
  await expect(session).toContainText("Completed");
  await expect(session).toContainText("worked 30m");
  await sheet.getByRole("checkbox", { name: "Complete First 2K run" }).click();
  await expect(sheet.getByRole("checkbox", { name: "Reopen First 2K run" })).toBeChecked();
  await sheet.getByRole("button", { name: "Close" }).click();

  // Goal progress updates (computed, never stored).
  await expect(page.getByRole("progressbar", { name: "Goal progress" })).toHaveAttribute("aria-valuenow", "100");
  await expect(page.getByRole("progressbar", { name: "Base building progress" })).toHaveAttribute(
    "aria-valuenow",
    "100",
  );

  // The work block is on the calendar, titled by its task.
  await nav(page, "Calendar").click();
  await page.getByRole("button", { name: "Day", exact: true }).click();
  await expect(page.locator(".fc-event", { hasText: "First 2K run" })).toBeVisible();

  // The dashboard reflects the focused time and the goal.
  await nav(page, "Command Center").click();
  await expect(page.getByText("Focused today").locator("..").locator("..")).toContainText("30m");
  await expect(page.getByRole("link", { name: /Run a 5K/ })).toContainText("100%");
});

test("redirects to sign-in when not authenticated", async ({ page }) => {
  await page.goto("/tasks");
  await expect(page).toHaveURL(/\/login/);
});

test("API health through the Next.js rewrite", async ({ request }) => {
  const res = await request.get("/api/v1/healthz");
  expect(res.ok()).toBe(true);
  expect(await res.json()).toEqual({ status: "ok" });
});

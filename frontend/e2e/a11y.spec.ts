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
  const result = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    // Older toasts sit faded behind the front one by design; axe can catch them mid-fade.
    .exclude('[data-sonner-toast][data-front="false"]')
    .analyze();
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
    // One walk through every page and state; it outgrew the default 60 s.
    test.setTimeout(180_000);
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
      "/focus",
      "/analytics",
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

    // A running focus timer (with the top-bar pill), then the reflection dialog.
    await page.goto("/focus");
    await page.getByText("Stopwatch", { exact: true }).click();
    await page.getByRole("button", { name: "Start focusing" }).click();
    await expect(page.getByRole("timer")).toBeVisible();
    await expect(page.getByRole("link", { name: /Focus timer/ })).toBeVisible();
    await audit(page, `${scheme} /focus running`);
    await page.getByRole("button", { name: "Stop and reflect" }).click();
    await page.getByLabel("Focus 7 of 10").check({ force: true });
    await audit(page, `${scheme} /focus reflection`);
    await page.getByRole("button", { name: "Save session" }).click();
    await expect(page.getByRole("button", { name: "Start focusing" })).toBeVisible();

    // Learning OS: the empty home, then a subject's topics, topic sheet, graph and resources.
    await page.goto("/learning");
    await expect(page.getByText("No subjects yet")).toBeVisible();
    await audit(page, `${scheme} /learning empty`);
    await page.getByRole("button", { name: "New subject" }).click();
    await page.getByRole("dialog").getByLabel("Name").fill("Probability");
    await page.getByRole("button", { name: "Create subject" }).click();
    await page.getByRole("link", { name: /Probability/ }).click();
    for (const title of ["Random variables", "Expectation"]) {
      await page.getByLabel("New topic").fill(title);
      await page.getByLabel("New topic").press("Enter");
      await expect(page.getByRole("button", { name: title, exact: true })).toBeVisible();
    }
    await audit(page, `${scheme} /learning/[subject] topics`);
    await page.getByRole("button", { name: "Expectation", exact: true }).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await audit(page, `${scheme} /learning topic sheet`);
    // Spaced repetition: a card, then completing the topic schedules revision 1.
    await page.getByRole("button", { name: "Add card" }).click();
    await page.getByLabel("Prompt").fill("What is E[X] for a fair die?");
    await page.getByLabel("Answer", { exact: true }).fill("3.5");
    await page.getByRole("button", { name: "Add card" }).click();
    await expect(page.getByText("What is E[X] for a fair die?")).toBeVisible();
    await page.getByRole("button", { name: "Done", exact: true }).click();
    await page.getByLabel("Status").selectOption("completed");
    await expect(page.getByText(/Revision 1 on/)).toBeVisible();
    await audit(page, `${scheme} /learning topic sheet with cards`);
    await page.keyboard.press("Escape");
    await page.getByRole("tab", { name: "Dependency graph" }).click();
    await audit(page, `${scheme} /learning/[subject] graph`);
    await page.getByRole("tab", { name: /Resources/ }).click();
    await audit(page, `${scheme} /learning/[subject] resources`);
    await page.goto("/learning");
    await expect(page.getByRole("link", { name: /Probability/ })).toBeVisible();
    await audit(page, `${scheme} /learning`);

    // Review: the summary, a card session with the answer shown, and the dashboard widget.
    await page.goto("/learning/review");
    await expect(page.getByRole("button", { name: /Start review/ })).toBeVisible();
    await audit(page, `${scheme} /learning/review`);
    await page.getByRole("button", { name: /Start review/ }).click();
    await page.getByRole("button", { name: /Show answer/ }).click();
    await expect(page.getByRole("button", { name: /^Good 3 · back in/ })).toBeVisible();
    await audit(page, `${scheme} /learning/review cards`);
    await page.goto("/dashboard");
    await expect(page.getByRole("link", { name: /Review 1 card/ })).toBeVisible();
    await audit(page, `${scheme} /dashboard with review`);

    // Habits: empty page, the form, then a habit ticked today (grid, today list, widget).
    await page.goto("/habits");
    await expect(page.getByText("No habits yet")).toBeVisible();
    await audit(page, `${scheme} /habits empty`);
    await page.getByRole("button", { name: "Add a habit" }).click();
    await page.getByText("Times a week", { exact: true }).click();
    await audit(page, `${scheme} /habits form`);
    await page.getByLabel("Habit", { exact: true }).fill("Stretch");
    await page.getByText("Every day", { exact: true }).click();
    await page.getByRole("button", { name: "Create habit" }).click();
    await page.getByRole("checkbox", { name: "Stretch done today" }).first().click();
    await expect(page.getByText("1 of 1 done")).toBeVisible();
    await audit(page, `${scheme} /habits`);
    await page.goto("/dashboard");
    await expect(page.getByRole("link", { name: "All habits" })).toBeVisible();
    await audit(page, `${scheme} /dashboard with habits`);

    // Analytics: focus insights (heatmap in both metrics) and learning insights.
    await page.goto("/focus/insights");
    await expect(page.getByRole("heading", { name: "When you focus best" })).toBeVisible();
    await audit(page, `${scheme} /focus/insights`);
    await page.getByRole("button", { name: "Focus rating" }).click();
    await audit(page, `${scheme} /focus/insights rating`);
    await page.goto("/learning/insights");
    await expect(page.getByRole("heading", { name: "Hours per subject" })).toBeVisible();
    await audit(page, `${scheme} /learning/insights`);

    // Projects: empty list, the form, then a project with a dated bug (board, list, timeline)
    // and the dashboard widget.
    await page.goto("/projects");
    await expect(page.getByText("No projects yet")).toBeVisible();
    await audit(page, `${scheme} /projects empty`);
    await page.getByRole("button", { name: "New project" }).first().click();
    await page.getByLabel("Name").fill("Command Center");
    await page.getByLabel(/Tech stack/).fill("Next.js, FastAPI");
    await audit(page, `${scheme} /projects form`);
    await page.getByRole("button", { name: "Create project" }).click();
    await expect(page.getByRole("heading", { name: "Command Center" })).toBeVisible();
    await page.getByRole("button", { name: "Bug" }).click();
    await page.getByLabel("Title").fill("Login loops");
    await page.getByLabel("Due date").fill(new Date().toISOString().slice(0, 10));
    await page.getByRole("button", { name: "Create task" }).click();
    await expect(page.getByText("Login loops").first()).toBeVisible();
    await audit(page, `${scheme} /projects/[id] board`);
    await page.getByRole("tab", { name: "List" }).click();
    await audit(page, `${scheme} /projects/[id] list`);
    await page.getByRole("tab", { name: "Timeline" }).click();
    await expect(page.getByRole("button", { name: /Login loops/ })).toBeVisible();
    await audit(page, `${scheme} /projects/[id] timeline`);
    await page.getByRole("tab", { name: "Code" }).click();
    await expect(page.getByText("GitHub isn't connected")).toBeVisible();
    await audit(page, `${scheme} /projects/[id] code`);
    await page.goto("/projects");
    await audit(page, `${scheme} /projects`);
    await page.goto("/dashboard");
    await expect(page.getByRole("link", { name: "All projects" })).toBeVisible();
    await audit(page, `${scheme} /dashboard with projects`);

    // Notes: empty list, a note with maths, code and a link, then search and preview.
    await page.goto("/notes");
    await expect(page.getByText("No notes here yet")).toBeVisible();
    await audit(page, `${scheme} /notes empty`);
    await page.getByRole("button", { name: "New note" }).first().click();
    await page.getByLabel("Title").fill("Graph search");
    await page
      .getByRole("combobox", { name: "Note text (markdown)" })
      .fill("BFS runs in $O(V+E)$. See [[Dijkstra]].\n\n```python\nqueue = []\n```");
    // The sidebar lists the link once the server has saved and parsed the text.
    await expect(page.getByText("missing")).toBeVisible();
    await audit(page, `${scheme} /notes/[id] edit`);
    await page.getByRole("button", { name: "Preview" }).click();
    await expect(page.getByRole("button", { name: "Dijkstra" })).toBeVisible();
    await audit(page, `${scheme} /notes/[id] preview`);
    await page.goto("/notes");
    await page.getByRole("searchbox", { name: "Search notes" }).fill("bfs");
    await expect(page.getByRole("link", { name: /Graph search/ })).toBeVisible();
    await audit(page, `${scheme} /notes search`);
    // Search by meaning: the same note, from the knowledge index.
    await page.getByRole("button", { name: "By meaning" }).click();
    await expect(page.getByRole("list", { name: "Search results" })).toBeVisible();
    await audit(page, `${scheme} /notes search by meaning`);

    // Journal: today's entry with mood, energy and a priority, then the index and widget.
    await page.goto("/journal");
    await audit(page, `${scheme} /journal empty`);
    await page.getByRole("link", { name: "Write today's entry" }).click();
    await page.getByLabel("4: Good").check({ force: true });
    await page.getByRole("textbox", { name: "What I accomplished" }).fill("Shipped notes");
    await page.getByRole("combobox", { name: "Add a priority" }).selectOption({ label: "Login loops" });
    await audit(page, `${scheme} /journal/[day] form`);
    await page.getByRole("button", { name: "Save entry" }).click();
    await expect(page.getByText("Saved", { exact: true })).toBeVisible();
    await page.goto("/journal");
    await expect(page.getByText("Shipped notes")).toBeVisible();
    await audit(page, `${scheme} /journal`);
    await page.goto("/dashboard");
    await expect(page.getByRole("link", { name: "Open today's entry" })).toBeVisible();
    await audit(page, `${scheme} /dashboard with journal and notes`);

    // Assistant (scripted on the e2e server): the empty page, an answer with lookups, a
    // proposed change and the Ctrl+J panel.
    await page.goto("/assistant");
    await expect(page.getByRole("heading", { name: "Ask about your plans" })).toBeVisible();
    await audit(page, `${scheme} /assistant empty`);
    await page.getByLabel("Ask the assistant").fill("How is my day?");
    await page.getByRole("button", { name: "Send" }).click();
    await expect(page.getByText("Your day looks clear.")).toBeVisible();
    await page.getByLabel("Ask the assistant").fill("Remind me to renew my passport");
    await page.getByRole("button", { name: "Send" }).click();
    await expect(page.getByRole("button", { name: "Approve" })).toBeVisible();
    await audit(page, `${scheme} /assistant with a proposal`);
    await page.getByRole("button", { name: "Dismiss" }).click();
    await page.goto("/dashboard");
    await page.keyboard.press("Control+j");
    await expect(page.getByRole("dialog", { name: "Assistant" })).toBeVisible();
    await audit(page, `${scheme} assistant panel`);
    await page.keyboard.press("Escape");
    // The notification bell (empty for a new account).
    await page.getByRole("button", { name: /^Notifications/ }).click();
    await expect(page.getByText("Nothing yet.", { exact: false })).toBeVisible();
    await audit(page, `${scheme} notification bell`);
    await page.keyboard.press("Escape");
    // The command palette, with search results.
    await page.keyboard.press("Control+k");
    await page.getByRole("combobox", { name: "Search or run a command" }).fill("login");
    await expect(page.getByRole("option", { name: /Login loops/ })).toBeVisible();
    await audit(page, `${scheme} command palette`);
    await page.keyboard.press("Escape");

    // Fitness: today's cards, a workout with a logged set, progress, library and targets.
    await page.goto("/fitness");
    await expect(page.getByRole("heading", { name: "This week" })).toBeVisible();
    await page.getByLabel("Meal").fill("Dal rice");
    await page.getByLabel("kcal").fill("600");
    await page.getByRole("button", { name: "Log meal" }).click();
    await expect(page.getByText("Dal rice")).toBeVisible();
    await audit(page, `${scheme} /fitness today`);
    await page.getByRole("button", { name: /Start workout/ }).click();
    await page.getByRole("menuitem", { name: "Empty workout" }).click();
    await expect(page).toHaveURL(/\/fitness\/workouts\//);
    await page.getByRole("combobox", { name: "Add an exercise" }).selectOption({ label: "Bench press" });
    await page.getByRole("button", { name: "Add", exact: true }).click();
    await page.getByLabel("Reps").fill("5");
    await page.getByLabel("kg").fill("60");
    await page.getByRole("button", { name: "Log set" }).click();
    await expect(page.getByText("5 × 60 kg")).toBeVisible();
    await audit(page, `${scheme} /fitness/workouts/[id]`);
    await page.getByRole("button", { name: "Finish workout" }).click();
    await expect(page).toHaveURL(/\/fitness$/);
    await page.getByRole("tab", { name: "Progress" }).click();
    await expect(page.getByRole("heading", { name: "Workouts per week" })).toBeVisible();
    await audit(page, `${scheme} /fitness progress`);
    await page.getByRole("tab", { name: "Routines & exercises" }).click();
    await page.getByRole("button", { name: "New routine" }).click();
    await audit(page, `${scheme} /fitness routine form`);
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "Targets" }).click();
    await expect(page.getByLabel("Workouts per week")).toBeVisible();
    await audit(page, `${scheme} /fitness targets`);
    await page.keyboard.press("Escape");
    await page.goto("/dashboard");
    await expect(page.getByRole("link", { name: "Open fitness" })).toBeVisible();
    await audit(page, `${scheme} /dashboard with fitness`);

    // Finance: an account first, then an expense, budgets and a recurring payment, a purchase
    // check, insights and the dashboard widget.
    await page.goto("/finance");
    await expect(page.getByRole("heading", { name: "New account" })).toBeVisible();
    await audit(page, `${scheme} /finance no accounts`);
    await page.getByLabel("Name").fill("HDFC");
    await page.getByLabel("Balance today (₹)").fill("50,000");
    await page.getByRole("button", { name: "Add account" }).click();
    await expect(page.getByText("₹50,000").first()).toBeVisible();
    await page.getByRole("tab", { name: "Overview" }).click();
    await page.getByLabel("Amount (₹)").fill("450");
    await page.getByLabel("Category").selectOption({ label: "Groceries" });
    await page.getByRole("button", { name: "Add expense" }).click();
    await expect(page.getByText("₹450").first()).toBeVisible();
    await audit(page, `${scheme} /finance overview`);
    await page.getByRole("tab", { name: "Transactions" }).click();
    await expect(page.getByRole("link", { name: "Export CSV" })).toBeVisible();
    await audit(page, `${scheme} /finance transactions`);
    await page.getByRole("tab", { name: "Plan" }).click();
    await page.getByLabel("Groceries").fill("8000");
    await page.getByLabel("Groceries").press("Enter");
    await page.getByLabel("Name").fill("Rent");
    await page.getByLabel("Amount (₹)").fill("22000");
    await page.getByRole("button", { name: "Add payment" }).click();
    await expect(page.getByText(/₹22,000 \/ month/)).toBeVisible();
    await audit(page, `${scheme} /finance plan`);
    await page.getByRole("tab", { name: "Insights" }).click();
    await expect(page.getByRole("heading", { name: "Spending by category" })).toBeVisible();
    await audit(page, `${scheme} /finance insights`);
    await page.getByRole("button", { name: "Purchase check" }).click();
    await page.getByLabel("Price (₹)").fill("3000");
    await page.getByRole("button", { name: "Check", exact: true }).click();
    await expect(page.getByText("Free cash after")).toBeVisible();
    await audit(page, `${scheme} /finance purchase check`);
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "Hide amounts" }).click();
    await expect(page.getByRole("button", { name: "Show amounts" })).toBeVisible();
    await page.getByRole("button", { name: "Show amounts" }).click();
    await page.goto("/dashboard");
    await expect(page.getByRole("link", { name: "Open finance" })).toBeVisible();
    await audit(page, `${scheme} /dashboard with finance`);

    // Reviews: this week so far (tasks, journal and money are in), then the monthly tab.
    await page.goto("/reviews");
    await expect(page.getByText("Tasks completed")).toBeVisible();
    const next = page.getByRole("button", { name: "Next week" });
    if (await next.isEnabled()) await next.click();
    await expect(page.getByText("So far")).toBeVisible();
    await audit(page, `${scheme} /reviews weekly`);
    await page.getByRole("tab", { name: "Monthly" }).click();
    await expect(page.getByRole("button", { name: "Previous month" })).toBeVisible();
    await audit(page, `${scheme} /reviews monthly`);
  });
}

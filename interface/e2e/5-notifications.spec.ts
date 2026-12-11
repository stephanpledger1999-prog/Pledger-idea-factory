import type { Page } from "@playwright/test";
import { expect, test } from "./fixtures";

// The seed makes ideas and artwork with no person behind them, so they are new for both
// Stephan and Dani. Each person keeps their own read state.
// Counters on the tabs of the place being shown (Library: Ideas; Projects: All projects)...
const count = (page: Page, href: string) => page.getByTestId("section-tabs").locator(`a[href="${href}"] [aria-label$=" new"]`);
// ...and on the sidebar's five places, which add up their tabs.
const sidebar = (page: Page, href: string) => page.locator(`aside a[href="${href}"] [aria-label$=" new"]`);

async function as(page: Page, who: string) {
  await page.goto("/settings");
  await page.locator("aside select").selectOption(who);
}

test("counters, Notification Center, grouped batch and opening an item", async ({ page, problems }) => {
  await as(page, "Stephan");
  await page.goto("/ideas");
  await expect(count(page, "/ideas")).toBeVisible();
  const before = Number(await count(page, "/ideas").innerText());
  expect(before).toBeGreaterThan(1);
  // Opening the section doesn't mark anything read.
  await page.reload();
  await expect(count(page, "/ideas")).toHaveText(String(before));

  // The bell lists the grouped notification; the center shows it with its items.
  await page.getByRole("button", { name: /^Notifications, \d+ unread$/ }).first().click();
  await page.getByRole("link", { name: "Notification Center", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Notification Center" })).toBeVisible();
  const group = page.getByRole("button", { name: new RegExp(`^${before} new ideas`) });
  await expect(group).toBeVisible();

  // Clicking it opens just that batch in the Idea Library.
  await group.click();
  await expect(page).toHaveURL(/\/ideas\?notification=\d+/);
  await expect(page.getByText("Showing the items from")).toBeVisible();

  // Opening one idea marks only that idea read.
  await page.locator("a[href^='/ideas/view?id=']").first().click();
  await expect(page).toHaveURL(/\/ideas\/view/);
  await expect(count(page, "/ideas")).toHaveText(String(before - 1));
  void problems;
});

test("Dani's state is separate, and new content arrives live without a refresh", async ({ browser, page, problems }) => {
  await as(page, "Stephan");
  await page.goto("/notifications");
  await page.getByRole("button", { name: "Mark all read" }).click();
  await page.goto("/ideas");
  await page.getByRole("button", { name: "Mark all new here read" }).click();
  await expect(count(page, "/ideas")).toHaveCount(0);

  const dani = await browser.newPage();
  await as(dani, "Dani");
  await dani.goto("/projects");
  // Stephan reading everything doesn't touch Dani's counters.
  await expect(sidebar(dani, "/library")).toBeVisible();
  const projectsBefore = (await count(dani, "/projects").count()) ? Number(await count(dani, "/projects").innerText()) : 0;

  // Stephan makes a project; Dani's sidebar counts it without reloading.
  const made = await page.request.post("/api/projects", {
    headers: { "X-Factory-Client": "command-center" },
    data: { actor: "Stephan", name: "Live counter e2e" },
  });
  expect(made.ok()).toBe(true);
  await expect(count(dani, "/projects")).toHaveText(String(projectsBefore + 1), { timeout: 20_000 });
  await expect(dani.getByText("Live counter e2e").first()).toBeVisible();
  // ...and it isn't "new" for Stephan, who made it.
  await expect(sidebar(page, "/projects")).toHaveCount(0);
  await dani.close();
  void problems;
});

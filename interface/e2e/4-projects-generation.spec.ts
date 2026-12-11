import { expect, test } from "./fixtures";

test.beforeEach(async ({ page }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
});

test("select artwork, create a project from it, and set a reference role", async ({ page, problems }) => {
  await page.goto("/artwork");
  await page.getByRole("button", { name: "Select several" }).click();
  await page.getByText("Wolf emblem", { exact: true }).click();
  const bar = page.getByTestId("selection-bar");
  await expect(bar).toContainText("1 selected");
  await bar.getByRole("button", { name: "Projects…" }).click();
  await bar.getByLabel("New project name").fill("Wolves e2e");
  await bar.getByRole("button", { name: "Create project from selection" }).click();
  await bar.getByRole("link", { name: "Wolves e2e" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Wolves e2e" })).toBeVisible();
  await expect(page.getByTestId("project-artwork")).toHaveCount(1);
  await page.getByRole("tab", { name: "References (advanced)" }).click();
  const member = page.getByTestId("project-member");
  await expect(member).toHaveCount(1);
  await member.getByLabel("Role of Wolf emblem").selectOption("style");
  await expect(member.getByLabel("Role of Wolf emblem")).toHaveValue("style");
  void problems;
});

test("artwork detail offers concept actions and Develop into a brand opens its options", async ({ page, problems }) => {
  await page.goto("/artwork");
  await page.getByText("Wolf emblem", { exact: true }).click();
  const panel = page.getByTestId("concept-panel");
  await expect(panel.getByRole("link", { name: "Develop into a brand" })).toBeVisible();
  await expect(panel.getByTestId("development-paths")).toContainText("source unchanged");
  await panel.getByRole("link", { name: "Develop into a brand" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Runs and all controls" })).toBeVisible();
  await expect(page.getByTestId("brand-options")).toContainText("Use the artwork's name");
  await expect(page.getByTestId("preview")).toContainText("Plan:");
  void problems;
});

test("global exclusion is inherited, conflicts are shown, and presets keep exclusions", async ({ page, problems }) => {
  await page.goto("/exclusions");
  const global = page.getByTestId("rules-global");
  await global.getByLabel("Search areas").fill("horror");
  await global.getByRole("button", { name: "Horror: Neutral" }).click(); // -> include is skipped for global
  await expect(global.getByTestId("rule-table")).toContainText("Horror");

  await page.goto("/generate");
  const gc = page.getByTestId("generation-control");
  await gc.getByLabel("Search areas").fill("horror");
  await expect(gc.getByTestId("area-tree")).toContainText("excluded via Horror");
  await gc.getByRole("button", { name: "Horror: Neutral" }).click(); // include
  await expect(page.getByTestId("conflicts")).toContainText("exclusion wins");
  await gc.getByLabel("Search areas").fill("gym");
  await gc.getByRole("button", { name: "Gym apparel: Neutral" }).click();
  await gc.getByLabel("Preset name").fill("Dark gym e2e");
  await gc.getByRole("button", { name: "Save as preset" }).click();
  await expect(gc.getByLabel("Preset", { exact: true })).toContainText("Dark gym e2e");

  // Clean up: remove the global rule (a person can; the factory can't).
  await page.goto("/exclusions");
  await page.getByTestId("rule-table").getByRole("button", { name: "Remove" }).first().click();
  await expect(page.getByTestId("rule-table")).toHaveCount(0);
  void problems;
});

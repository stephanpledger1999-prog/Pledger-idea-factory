import { expect, test } from "./fixtures";

// Creative Intelligence Engine (ADR 0030) screens, without any model call.
test("artwork shows design quality apart from production checks, and takes aspect feedback", async ({ page, problems }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  await page.goto("/artwork");
  await page.getByText("Wolf emblem", { exact: true }).click();
  const panel = page.getByTestId("quality-panel");
  await expect(panel).toContainText("Design quality");
  await expect(panel).toContainText("No art director review yet.");
  await expect(panel).toContainText("judged separately");
  const taste = page.getByTestId("taste-buttons");
  await taste.getByRole("button", { name: "Like the style", exact: true }).click();
  await expect(taste.getByRole("button", { name: "Like the style", exact: true })).toHaveAttribute("aria-pressed", "true");
  // Pressing it again takes it back.
  await taste.getByRole("button", { name: "Like the style", exact: true }).click();
  await expect(taste.getByRole("button", { name: "Like the style", exact: true })).toHaveAttribute("aria-pressed", "false");
  await page.goto("/settings");
  await expect(page.getByText("Your Creative DNA")).toBeVisible();
  await expect(page.getByText(/Not enough feedback yet/)).toBeVisible();
  void problems;
});

test("Create offers quality modes for image work, and the benchmark page explains itself", async ({ page, problems }) => {
  await page.goto("/create?make=artwork");
  const create = page.getByTestId("quality-mode");
  await expect(create.getByLabel("Quality mode")).toHaveValue("balanced");
  await create.getByLabel("Quality mode").selectOption("deep_exploration");
  await expect(create).toContainText("deliberately different alternatives");
  await page.goto("/generate");
  const control = page.getByTestId("generation-control").first();
  await control.getByRole("button", { name: "Standalone artwork" }).click();
  const mode = control.getByLabel("Quality mode");
  await expect(mode).toHaveValue("balanced");
  await mode.selectOption("high_quality");
  await expect(control.getByTestId("quality-mode")).toContainText("one targeted fix");
  await control.getByLabel("Straight to images").check();
  await expect(mode).toBeDisabled();
  await expect(control.getByRole("button", { name: "New physical products (inventions)" })).toBeVisible();
  await page.goto("/benchmark");
  await expect(page.getByRole("heading", { level: 1, name: "Design benchmark" })).toBeVisible();
  await expect(page.getByText(/No benchmark yet/)).toBeVisible();
  void problems;
});

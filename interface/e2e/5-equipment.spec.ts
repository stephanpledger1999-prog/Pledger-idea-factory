import { expect, test } from "./fixtures";

test.beforeEach(async ({ page }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
});

test("equipment registry: browse, own nothing by default, add a planned machine, see evidence", async ({ page, problems }) => {
  await page.goto("/equipment");
  await expect(page.getByRole("heading", { level: 1, name: "Equipment" })).toBeVisible();
  await page.getByRole("button", { name: "Equipment Library" }).click();
  await page.getByLabel("Search machines").fill("P2S");
  await page.getByRole("button", { name: "xTool P2S 55W" }).click();
  const panel = page.getByTestId("model-panel");
  await expect(panel).toContainText("from a cited source");
  await expect(panel).toContainText("prohibited");
  await expect(panel.getByTestId("opportunity")).toContainText("not of customers");

  await page.getByRole("button", { name: "My Equipment", exact: true }).click();
  const form = page.getByTestId("holding-form");
  await form.getByLabel("Machine").selectOption({ label: "Procolored F13 Panda" });
  await form.getByLabel("Capability class").selectOption("planned");
  await form.getByRole("button", { name: "Add to My Equipment" }).click();
  await expect(page.getByText("planned purchase (1)")).toBeVisible();
  // Owned needs confirmation
  await form.getByLabel("Capability class").selectOption("current");
  await expect(form.getByRole("button", { name: "Add to My Equipment" })).toBeDisabled();
  void problems;
});

test("Generation Control Center: equipment selection shows in the preview and owned-only is blocked", async ({ page, problems }) => {
  await page.goto("/generate");
  const sel = page.getByTestId("equipment-selection");
  await sel.getByLabel("Equipment strategy").selectOption("current");
  await expect(sel).toContainText("an owned-only run is blocked");
  await expect(page.getByTestId("conflicts")).toContainText("owned and verified");
  await sel.getByLabel("Equipment strategy").selectOption("individual");
  await sel.getByRole("button", { name: "Show DTF printing types" }).click();
  await sel.getByRole("button", { name: "DTF printer", exact: true }).click();
  await expect(page.getByTestId("equipment-preview")).toContainText("DTF printer");
  void problems;
});

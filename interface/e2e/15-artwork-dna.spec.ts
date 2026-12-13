import { expect, test } from "./fixtures";

// Artwork DNA (ADR 0035) screens, without any model call: the seed holds one analysed DNA.
test("artwork DNA: read, adjust with locks, preview generation guidance, save as a style", async ({ page, problems }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  await page.goto("/artwork");
  await page.getByText("Wolf emblem", { exact: true }).click();
  const panel = page.getByTestId("dna-panel");
  await expect(panel).toContainText("Artwork DNA");
  await expect(panel).toContainText("as analysed");
  await expect(panel.getByTestId("dna-influences")).toContainText("Traditional engraving");
  await expect(panel.getByTestId("dna-influences")).toContainText("50%");
  await expect(panel).toContainText("not a measurement");
  await expect(panel.getByTestId("dna-brief-match")).toContainText("a crown");

  // Edit: lock engraving at 70%; the rest re-balance so influences still add up to 100.
  await panel.getByRole("button", { name: "Edit DNA" }).click();
  const editor = panel.getByTestId("dna-editor");
  await editor.getByLabel("Traditional engraving percent").fill("70");
  await expect(editor.getByLabel("Heraldry percent")).toHaveValue("18");
  await expect(editor.getByLabel("Tattoo flash percent")).toHaveValue("12");
  await editor.getByRole("button", { name: "Save adjusted DNA" }).click();
  await expect(panel).toContainText("adjusted (rev 1)");
  await expect(panel.getByTestId("dna-influences")).toContainText("70%");

  // Generate using this style: keep/change and fidelity, preview the guidance only.
  await panel.getByRole("button", { name: "Generate using this style" }).click();
  const gen = panel.getByTestId("dna-generate");
  await expect(gen.getByLabel("keep Subject")).toBeDisabled();
  await gen.getByText("Experimental reinterpretation").click();
  await gen.getByRole("button", { name: "Show the guidance" }).click();
  await expect(gen.getByTestId("dna-guidance")).toContainText("STYLE DNA");
  await expect(gen.getByTestId("dna-guidance")).toContainText("never reproduce");
  await gen.getByRole("button", { name: "Cancel" }).click();

  // Save as a style in the shared library.
  await panel.getByRole("button", { name: "Save as style" }).click();
  const save = panel.getByTestId("dna-save-style");
  await save.getByLabel("Style name").fill("Wolf ink");
  await save.getByRole("button", { name: "Save style" }).click();
  await expect(panel.getByTestId("dna-style-saved")).toContainText("Saved “Wolf ink”");

  // Back to the analysed DNA: the edit stays in the history.
  await panel.getByRole("button", { name: "Reset to analysed" }).click();
  await expect(panel.getByTestId("dna-influences")).toContainText("50%");
  void problems;
});

test("DNA page: search by characteristics and list saved DNA", async ({ page, problems }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  await page.goto("/dna");
  await expect(page.getByRole("heading", { level: 1, name: "Artwork DNA" })).toBeVisible();
  const terms = page.getByTestId("dna-search-terms");
  await terms.getByLabel("Characteristic").fill("distressed");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByTestId("dna-search-results")).toContainText("Wolf emblem");
  await terms.getByLabel("Condition type").selectOption("intensity");
  await terms.getByLabel("Intensity").selectOption("contrast");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByTestId("dna-search-results")).toContainText("Wolf emblem");
  await page.getByRole("tab", { name: "Compare" }).click();
  await expect(page.getByTestId("dna-picker")).toContainText("Wolf emblem");
  await page.getByRole("tab", { name: "Saved DNA" }).click();
  await expect(page.getByTestId("dna-profiles")).toBeVisible();
  await page.getByRole("tab", { name: "What we like" }).click();
  await expect(page.getByTestId("dna-preferences")).toContainText("never applied to new runs automatically");
  void problems;
});

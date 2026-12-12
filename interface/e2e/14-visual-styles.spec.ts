import { expect, test } from "./fixtures";

// Visual Style Studio (ADR 0034) without any model call: browse and blend styles, see how
// they combine and what clashes, lock and surprise, save a preset; choose styles for one
// batch in Create; restyle a Studio version with a quick transform.

test("browse, blend, fix a clash, surprise with a lock, and save a preset", async ({ page, problems }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  await page.goto("/styles");
  await expect(page.getByRole("heading", { level: 1, name: "Visual styles" })).toBeVisible();
  const studio = page.getByTestId("styles-page");
  const browser = studio.getByTestId("style-browser");
  // Cards show drawn swatches until sample images exist, and say so.
  await expect(browser.getByTestId("style-card-seinen")).toContainText("swatch");
  await expect(browser.getByTestId("style-card-seinen")).toContainText("Seinen");

  await browser.getByTestId("style-card-seinen").locator("button").first().click();
  await browser.getByLabel("Search styles").fill("engrav");
  await browser.getByTestId("style-card-engraving").locator("button").first().click();
  // Favourite toggles (and stays toggled when the test is retried on the same database).
  const star = browser.getByTestId("style-card-engraving").getByRole("button", { name: /favorite engraving$/i });
  const was = await star.getAttribute("aria-pressed");
  await star.click();
  await expect(star).toHaveAttribute("aria-pressed", was === "true" ? "false" : "true");

  const chips = studio.getByTestId("style-chips");
  await expect(chips.getByTestId("chip-seinen")).toBeVisible();
  await expect(chips.getByTestId("chip-engraving")).toBeVisible();
  await expect(studio.getByTestId("style-summary")).toContainText("Seinen ★");
  // How they combine: one owner per aspect.
  const plan = studio.getByTestId("blend-plan");
  await expect(plan).toContainText("How they will be combined");
  await expect(plan).toContainText("Seinen");
  await plan.getByRole("button", { name: /Exact wording/ }).click();
  await expect(studio.getByTestId("style-wording")).toContainText("One coherent style, not a collage.");

  // Two colour treatments that clash, and the suggested swap fixes it.
  await browser.getByLabel("Search styles").fill("pure black");
  await browser.getByTestId("style-card-pure_bw").locator("button").first().click();
  await browser.getByLabel("Search styles").fill("full colour");
  await browser.getByTestId("style-card-full_color").locator("button").first().click();
  await expect(studio.getByTestId("style-conflicts")).toContainText("clash");
  await studio.getByTestId("style-suggestions").getByRole("button", { name: /^(Swap|Remove) / }).first().click();
  await expect(studio.getByTestId("blend-plan")).not.toContainText("clash");

  // Lock one style; Surprise me keeps it.
  await chips.getByTestId("chip-seinen").getByRole("button", { name: /lock/ }).click();
  await studio.getByRole("button", { name: /Surprise me/ }).click();
  await expect(chips.getByTestId("chip-seinen")).toContainText("locked");

  // AI recommend says why, and that it is rule-based.
  await studio.getByRole("button", { name: /AI recommend/ }).click();
  await expect(studio.getByTestId("style-reasons")).toContainText(/rule/i);

  await studio.getByRole("button", { name: "Save as preset" }).click();
  await studio.getByLabel("Preset name").fill("Locked seinen mix");
  await studio.getByRole("button", { name: "Save", exact: true }).click();
  await expect(studio.getByTestId("style-preset-select")).toContainText("Locked seinen mix");
  await page.reload();
  await expect(page.getByTestId("preset-list")).toContainText("Locked seinen mix");
  void problems;
});

test("choose styles for one batch in Create", async ({ page, problems }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  await page.goto("/create");
  const card = page.getByTestId("direction-card").filter({ hasText: "Anime Gym Streetwear" }).first();
  await card.click();
  const panel = page.getByTestId("batch-styles");
  await expect(panel).toBeVisible();
  await panel.getByRole("button", { name: /Styles/ }).first().click();
  await panel.getByTestId("style-browser").getByLabel("Search styles").fill("woodcut");
  await panel.getByTestId("style-card-woodcut").locator("button").first().click();
  await expect(panel).toContainText("this batch only");
  await expect(panel.getByTestId("chip-woodcut")).toBeVisible();
  void problems;
});

test("restyle a Studio version as an engraving, original kept", async ({ page, problems }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  await page.goto("/studio");
  await page.getByPlaceholder("Search the Artwork Library…").fill("Wolf");
  await page.getByRole("button", { name: "Wolf emblem" }).first().click();
  await expect(page).toHaveURL(/design=/);
  await page.getByText("Advanced: change the whole image").click();
  await page.getByRole("button", { name: "Refine this version" }).click();
  const restyle = page.getByTestId("restyle");
  await restyle.getByTestId("quick-engraved").click();
  await page.getByRole("button", { name: "Preview instructions" }).click();
  await expect(page.getByText(/Redraw it in a new artistic treatment\./)).toBeVisible();
  await expect(page.getByText(/Preserve the subject, composition, proportions/)).toBeVisible();
  void problems;
});

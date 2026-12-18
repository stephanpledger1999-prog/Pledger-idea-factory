import { expect, test } from "./fixtures";

// A concept board (ADR 0039), seeded by factory/tests/e2e_seed.py; no model call.
const BOARD = "00000000-0000-4000-8000-0000000000b0";

test("a concept board shows six concepts with what they mean, and choosing one readies the draw", async ({ page, problems }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  await page.goto(`/concepts?id=${BOARD}`);
  await expect(page.getByRole("heading", { level: 1, name: "Concept boards" })).toBeVisible();
  const cards = page.getByTestId("board-grid").getByTestId("board-concept");
  await expect(cards).toHaveCount(6);
  const first = cards.first();
  await expect(first).toContainText("Board concept 0");
  await expect(first).toContainText("Body language");
  await expect(first).toContainText("Human experience: training after heartbreak");
  await expect(first).toContainText("Why someone would wear it");
  await first.getByRole("button", { name: "The subject" }).click();
  await expect(first).toContainText("Gaze: lowered");

  // Refining offers examples in plain words.
  await first.getByRole("button", { name: "Refine", exact: true }).click();
  await first.getByRole("button", { name: "Less literal" }).click();
  await expect(first.getByLabel("What to change")).toHaveValue("Less literal");

  await expect(page.getByRole("button", { name: "Choose concepts to draw" })).toBeDisabled();
  await first.getByRole("button", { name: "Choose", exact: true }).click();
  await expect(first).toContainText("chosen");
  await expect(page.getByRole("button", { name: "Draw 1 chosen" })).toBeEnabled();

  // The seventh waits under More.
  await page.getByRole("button", { name: "Show" }).click();
  await expect(page.getByText("Board concept 6")).toBeVisible();
  // Leave the board as seeded (a retry starts from the same state).
  await first.getByRole("button", { name: "Unchoose" }).click();
  await expect(page.getByRole("button", { name: "Choose concepts to draw" })).toBeDisabled();
  void problems;
});

test("Create offers concepts first", async ({ page, problems }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  await page.goto("/create");
  // An earlier spec may have saved the starter already; then its card is there instead.
  const saved = page.getByTestId("direction-card").filter({ hasText: "Anime Gym Streetwear" });
  const starter = page.getByTestId("starter-anime_gym_streetwear");
  await expect(saved.or(starter).first()).toBeVisible();
  if (await saved.count()) {
    await saved.first().click();
  } else {
    await starter.click();
    await page.getByTestId("direction-editor").getByRole("button", { name: "Save direction" }).click();
  }
  await expect(page).toHaveURL(/direction=/);
  await page.getByTestId("concept-board-toggle").getByRole("checkbox").check();
  await expect(page.getByRole("button", { name: "Write concepts to choose from" })).toBeVisible();
  void problems;
});

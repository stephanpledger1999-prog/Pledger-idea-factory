import { expect, test } from "./fixtures";

// Saved creative directions and the actions beside each result (ADR 0031), without any model call.
const RUN = "00000000-0000-4000-8000-0000000000e2"; // seeded by factory/tests/e2e_seed.py

test("save Anime Gym Streetwear, check the summary, and start a batch from it", async ({ page, problems }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  await page.goto("/create");
  await page.getByTestId("starter-anime_gym_streetwear").click();
  const editor = page.getByTestId("direction-editor");
  await expect(editor.getByLabel("Direction name")).toHaveValue("Anime Gym Streetwear");
  await expect(editor.getByLabel("Slogan tone")).toHaveValue(/serious lifting language/);
  // The starter is the mature look: symbolic, mature, no chibi; the type sits behind the art.
  await expect(editor.getByTestId("control-maturity-mature")).toHaveAttribute("aria-checked", "true");
  await expect(editor.getByLabel("Looks to avoid")).toHaveValue(/chibi characters/);
  await editor.getByRole("button", { name: "Save direction" }).click();
  await expect(page).toHaveURL(/direction=/);
  const card = page.getByTestId("direction-card").filter({ hasText: "Anime Gym Streetwear" });
  await expect(card).toHaveAttribute("aria-checked", "true");

  const summary = page.getByLabel("Summary of the brief");
  await expect(summary).toHaveValue(/Creative direction: Anime Gym Streetwear/);
  await expect(summary).toHaveValue(/4 clearly different interpretations/);
  await page.getByTestId("way-idea").click();
  await page.getByLabel("Your idea").fill("a lifter mid-deadlift with a glowing aura");
  await expect(summary).toHaveValue(/glowing aura/);
  await page.getByTestId("variety-explore").click();
  await page.getByLabel("How many").selectOption("6");
  await expect(summary).toHaveValue(/6 clearly different/);
  // A person's edit to the summary is what the run is told.
  await summary.fill("Creative direction: Anime Gym Streetwear. Make 6 pieces about leg day.");
  await expect(page.getByText("You changed this summary")).toBeVisible();

  // Record the run without starting a job (no model in the browser tests).
  await page.route("**/api/generation/runs", async (route) => {
    const body = JSON.parse(route.request().postData() ?? "{}");
    await route.continue({ postData: JSON.stringify({ ...body, start: false }) });
  });
  await page.getByRole("button", { name: "Generate 6" }).click();
  await expect(page).toHaveURL(/run=/);
  await expect(page.getByTestId("direction-results")).toBeVisible();
  await expect(page.getByTestId("start-from-scratch")).toBeVisible();
  await page.getByTestId("start-from-scratch").click();
  await expect(page.getByTestId("make-artwork")).toBeVisible();
  void problems;
});

test("keep the illustration, try slogans, give feedback and try it on a tee", async ({ page, problems }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  await page.goto("/create");
  await page.getByTestId("direction-card").filter({ hasText: "Anime Gym Streetwear" }).click();
  await expect(page).toHaveURL(/direction=/);
  const url = new URL(page.url());
  await page.goto(`/create?direction=${url.searchParams.get("direction")}&run=${RUN}`);
  const result = page.getByTestId("result-card").filter({ hasText: "Wolf emblem" });
  await expect(result.getByTestId("result-slogan")).toContainText("LONE WOLF PR");

  // Keep artwork, try new slogans: write one and use it. The artwork stays the same.
  await result.getByRole("button", { name: "Keep artwork, try new slogans" }).click();
  const slogans = result.getByTestId("slogan-panel");
  await expect(slogans).toContainText("LONE WOLF PR");
  await slogans.getByLabel("Your own slogan").fill("NO SPOTTER NEEDED");
  await slogans.getByRole("button", { name: "Use it" }).click();
  await expect(slogans.getByRole("button", { name: "✓ chosen" })).toHaveCount(1);
  await expect(result.getByTestId("result-slogan")).toContainText("NO SPOTTER NEEDED");
  await slogans.getByRole("button", { name: "Use this" }).click();
  await expect(result.getByTestId("result-slogan")).toContainText("LONE WOLF PR");

  // Quick feedback, and it shows up to review in Settings.
  await result.getByRole("button", { name: "Favorite", exact: true }).click();
  await expect(result.getByRole("button", { name: "Favorite", exact: true })).toHaveAttribute("aria-pressed", "true");

  // Keep slogan, explore artwork carries the slogan into the next batch's summary.
  await result.getByRole("button", { name: "Keep slogan, explore artwork" }).click();
  await expect(page.getByTestId("carry")).toContainText("LONE WOLF PR");
  await expect(page.getByLabel("Summary of the brief")).toHaveValue(/LONE WOLF PR/);

  // Try on a shirt: the Front + Back showcase opens with the art and the slogan placed.
  await result.getByTestId("try-on").click();
  await expect(page).toHaveURL(/\/showcase\?.*headline=LONE/);
  await expect(page.getByTestId("showcase-editor")).toBeVisible();

  await page.goto("/settings");
  const learned = page.getByTestId("learned-preferences");
  await expect(learned).toContainText("Wolf emblem");
  await learned.getByRole("button", { name: /Forget Favorite on Wolf emblem/ }).click();
  await expect(learned).toContainText("Nothing learned yet");
  void problems;
});

import { expect, test } from "./fixtures";

// Art knowledge library, pipeline settings and the knowledge picker (ADR 0032), without any model call.

test("read a seeded principle with its sources, add an entry and review it", async ({ page, problems }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  await page.goto("/knowledge");
  await expect(page.getByRole("heading", { name: "Art knowledge" })).toBeVisible();

  // A seeded entry shows its reasons and where it comes from, labelled as not checked by a person.
  await page.getByLabel("Search knowledge").fill("negative space");
  await page.getByRole("button", { name: /^Negative space/ }).first().click();
  await expect(page).toHaveURL(/key=negative_space/);
  const detail = page.getByTestId("knowledge-detail");
  await expect(detail.getByRole("heading", { name: "Negative space" })).toBeVisible();
  await expect(detail).toContainText(/not checked by a person|Reviewed by/);
  await expect(detail).toContainText(/Why it works/i);

  // A person adds an entry; it is labelled as theirs, and they can mark it checked.
  const name = `Chalk hatching ${Date.now()}`;
  await page.getByRole("button", { name: "Add an entry" }).click();
  const form = page.getByTestId("knowledge-form");
  await form.getByLabel("Name").fill(name);
  await form.getByLabel("What it is (one or two sentences)").fill("Directional chalk strokes that build tone.");
  await form.getByLabel("Why it works (the reason, not a definition)").fill("The eye reads stroke density as value and stroke direction as form.");
  await form.getByRole("button", { name: "Add to the library" }).click();
  await expect(detail.getByRole("heading", { name })).toBeVisible();
  await expect(detail).toContainText("Added by Stephan");
  await detail.getByRole("button", { name: "I checked it against its sources" }).click();
  await expect(detail).toContainText("Reviewed by Stephan");
  void problems;
});

test("pipeline settings and building a batch on chosen knowledge", async ({ page, problems }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  const card = page.locator("section").filter({ hasText: "Creative pipeline" });
  await expect(card.getByRole("radio", { name: /Artistic pipeline/ })).toBeChecked();
  // Claude may critique only after it passes the vision check on this computer.
  await expect(card.getByRole("radio", { name: /^Claude/ })).toBeDisabled();
  await expect(card).toContainText("vision-check");

  await page.goto("/create");
  const cards = page.getByTestId("direction-card");
  await expect(cards.or(page.getByTestId("starter-anime_gym_streetwear")).first()).toBeVisible();
  if ((await cards.count()) === 0) {
    await page.getByTestId("starter-anime_gym_streetwear").click();
    await page.getByTestId("direction-editor").getByRole("button", { name: "Save direction" }).click();
  } else {
    await cards.first().click();
  }
  await expect(page).toHaveURL(/direction=/);
  await page.getByRole("button", { name: /Advanced/ }).click();
  const picker = page.getByTestId("knowledge-picker");
  await picker.getByLabel("Search art knowledge").fill("negative space");
  // The pick travels with the run's settings (the preview is asked with them).
  const preview = page.waitForRequest((r) => r.url().endsWith("/api/generation/preview") && (r.postData() ?? "").includes('"pin":["negative_space"]'));
  await picker.getByRole("listitem").filter({ hasText: /^Negative space ·/ }).getByRole("button", { name: "Build on" }).click();
  await expect(picker).toContainText("Build on:");
  await preview;
  void problems;
});

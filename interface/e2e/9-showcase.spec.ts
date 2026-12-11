import { expect, test } from "./fixtures";

// Front + Back showcase without any model call: choose a shirt, put the seeded emblem on
// the front and the back with lettering, move one side on its own, switch between
// "Edit placement" and "Realistic preview", save, and reopen.
test("Showcase: choose shirt, front and back art, adjust, preview, save and reopen", async ({ page, problems }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  await page.goto("/create");
  await page.getByTestId("create-showcase").click();
  await expect(page).toHaveURL(/showcase\?new=1/);

  await page.getByTestId("color-charcoal").click();
  await expect(page.getByTestId("color-charcoal")).toHaveAttribute("aria-checked", "true");
  await page.getByRole("button", { name: "Next: front artwork" }).click();
  await page.getByRole("button", { name: /Wolf emblem/ }).first().click();
  await page.getByRole("button", { name: "Left chest" }).first().click();
  await page.getByRole("button", { name: "Next: back artwork" }).click();
  await page.getByRole("button", { name: /Wolf emblem/ }).first().click();
  await page.getByLabel("Headline lettering").fill("PACK STRONG");
  await page.getByRole("button", { name: "Next: adjust placement" }).click();

  // each side moves on its own
  const front = page.getByTestId("layer-front-art").locator("image");
  const back = page.getByTestId("layer-back-art").locator("image");
  await expect(front).toBeVisible();
  const b0 = (await back.boundingBox())!;
  const f0 = (await front.boundingBox())!;
  await page.mouse.move(f0.x + f0.width / 2, f0.y + f0.height / 2);
  await page.mouse.down();
  await page.mouse.move(f0.x + f0.width / 2 - 30, f0.y + f0.height / 2 + 20, { steps: 5 });
  await page.mouse.up();
  const f1 = (await front.boundingBox())!;
  expect(Math.round(f1.x)).not.toBe(Math.round(f0.x));
  const b1 = (await back.boundingBox())!;
  expect(Math.round(b1.x)).toBe(Math.round(b0.x));

  // rotate the back art by the exact-size box
  await page.getByTestId("layer-back-art").click();
  await page.getByLabel("Rotation (°)").fill("8");
  await expect(page.getByLabel("Rotation (°)")).toHaveValue("8");

  await page.getByTestId("view-preview").click();
  await expect(page.getByTestId("showcase-preview")).toBeVisible({ timeout: 60_000 });
  await page.getByTestId("view-edit").click();
  await expect(page.getByTestId("stage-front")).toBeVisible();

  await page.getByRole("button", { name: "Next: preview" }).click();
  await expect(page.getByTestId("showcase-preview")).toBeVisible({ timeout: 60_000 });
  await page.getByRole("button", { name: "Next: save" }).click();
  await page.getByLabel("Showcase name").fill("Pack Strong tee");
  await page.getByRole("button", { name: "Save showcase" }).click();
  await expect(page.getByTestId("saved-files")).toContainText("Back print file", { timeout: 90_000 });
  await expect(page).toHaveURL(/showcase\?id=/);

  await page.goto("/showcase");
  await page.getByTestId("showcase-card").filter({ hasText: "Pack Strong tee" }).click();
  await expect(page.getByLabel("Headline lettering")).toHaveCount(0);
  await expect(page.getByTestId("layer-back-text")).toContainText("PACK STRONG");
  await expect(page.getByRole("button", { name: "Charcoal" })).toHaveAttribute("aria-pressed", "true");
  expect(problems).toEqual([]);
});

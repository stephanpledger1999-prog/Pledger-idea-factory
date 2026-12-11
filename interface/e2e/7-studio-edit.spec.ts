import { expect, settledBox, test } from "./fixtures";

// The guided Studio flow without any model call: choose artwork, select part of it with
// the brush (undo, redo, erase), preview the area-edit instruction, then place the art and
// a separate line of text on a tee, move and resize them, save, and reopen the layout.
test("Studio: select an area, then arrange art and text on a tee, save and reopen", async ({ page, problems }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  await page.goto("/studio");
  await page.getByPlaceholder("Search the Artwork Library…").fill("Wolf");
  await page.getByRole("button", { name: "Wolf emblem" }).first().click();
  await expect(page).toHaveURL(/design=/);
  for (const step of ["1. Choose artwork", "2. Edit artwork", "3. Place on product", "4. Save"]) {
    await expect(page.getByRole("button", { name: step })).toBeVisible();
  }
  await page.getByRole("button", { name: "Next: edit this artwork →" }).click();
  await page.getByRole("tab", { name: "Change an area with AI" }).click();

  // Select area with the brush; undo and redo; the selection count follows.
  const canvas = page.getByTestId("selection-canvas");
  await expect(canvas).toBeVisible();
  const share = page.getByTestId("selection-share");
  await expect(share).toHaveText("Nothing selected yet");
  const box = await settledBox(page, canvas);
  await page.mouse.move(box.x + box.width * 0.2, box.y + box.height * 0.8);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * 0.8, box.y + box.height * 0.8, { steps: 8 });
  await page.mouse.up();
  await expect(share).toHaveText(/% of the image selected/);
  await page.getByRole("button", { name: "Undo", exact: true }).first().click();
  await expect(share).toHaveText("Nothing selected yet");
  await page.getByRole("button", { name: "Redo", exact: true }).first().click();
  await expect(share).toHaveText(/% of the image selected/);
  const before = await share.textContent();
  await page.getByRole("button", { name: "Erase selection" }).click();
  await page.mouse.move(box.x + box.width * 0.2, box.y + box.height * 0.8);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * 0.45, box.y + box.height * 0.8, { steps: 4 });
  await page.mouse.up();
  await expect(share).not.toHaveText(before ?? "");

  await expect(page.getByRole("button", { name: "Make the edit" })).toBeDisabled();
  await page.getByLabel("What should change here?").fill("a heavier condensed lettering style");
  await expect(page.getByRole("button", { name: "Make the edit" })).toBeEnabled();
  await page.getByText("More options").click();
  await page.getByRole("button", { name: "Show the instruction" }).click();
  await expect(page.getByTestId("area-instruction")).toContainText("CHANGE in the highlighted area: a heavier condensed lettering style.");
  await expect(page.getByText("Applied locally").first()).toBeVisible();

  // Place on product: drag the art, then out of the print area (warned), undo.
  await page.getByRole("button", { name: "Next: place on product →" }).click();
  const art = page.getByTestId("layer-art").locator("image");
  await expect(art).toBeVisible();
  const a = (await art.boundingBox())!;
  await page.mouse.move(a.x + a.width / 2, a.y + a.height / 2);
  await page.mouse.down();
  await page.mouse.move(a.x + a.width / 2 + a.width, a.y + a.height / 2, { steps: 6 });
  await page.mouse.up();
  await expect(page.getByTestId("arranger-warnings")).toContainText("outside the print area");
  await page.getByRole("button", { name: "Undo", exact: true }).click();
  await expect(page.getByTestId("arranger-warnings")).not.toContainText("outside the print area");

  // Resize from a corner (proportions kept).
  const handle = page.getByTestId("resize-handle").nth(2);
  const h = (await handle.boundingBox())!;
  await page.mouse.move(h.x + h.width / 2, h.y + h.height / 2);
  await page.mouse.down();
  await page.mouse.move(h.x - a.width * 0.2, h.y - a.width * 0.2, { steps: 4 });
  await page.mouse.up();
  const smaller = (await art.boundingBox())!;
  expect(smaller.width).toBeLessThan(a.width);

  // A separate line of text, moved on its own.
  await page.getByRole("button", { name: "Add text" }).click();
  await page.getByLabel("Wording").fill("EST 2026");
  await page.getByLabel("Font").selectOption("Georgia");
  const text = page.getByTestId("layer-text").locator("text");
  const t = (await text.boundingBox())!;
  await page.mouse.move(t.x + t.width / 2, t.y + t.height / 2);
  await page.mouse.down();
  await page.mouse.move(t.x + t.width / 2 - 30, t.y + t.height / 2 - 20, { steps: 4 });
  await page.mouse.up();
  const moved = (await text.boundingBox())!;
  expect(Math.round(moved.x)).not.toBe(Math.round(t.x));
  const artAfter = (await art.boundingBox())!;
  expect(Math.round(artAfter.x)).toBe(Math.round(smaller.x));

  // Stepping away does not lose the draft; the Save step says it is not saved yet.
  await page.getByRole("button", { name: "4. Save" }).click();
  await expect(page.getByTestId("unsaved-layout")).toBeVisible();
  await page.getByRole("button", { name: "Back to the product to save them" }).click();
  await expect(page.getByRole("button", { name: "Text: EST 2026" })).toBeVisible();
  expect(Math.round((await text.boundingBox())!.x)).toBe(Math.round(moved.x));

  await page.getByLabel("Layout name").fill("Wolf tee back");
  await page.getByRole("button", { name: "Save layout" }).click();
  const saved = page.getByTestId("saved-layout").filter({ hasText: "Wolf tee back" });
  await expect(saved).toBeVisible();
  await expect(saved).toContainText("2 layers");
  await expect(page.getByTestId("unsaved-layout")).toHaveCount(0);

  // Reopen: the same layers come back.
  await saved.getByRole("button", { name: "Reopen" }).click();
  await expect(page.getByRole("button", { name: "Text: EST 2026" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Art v1" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Save changes" })).toBeVisible();
  void problems;
});

import type { Page } from "@playwright/test";
import { expect, settledBox, test } from "./fixtures";

// The layered editor without any model call: add a slogan, move it, unlock proportions and
// stretch it wider; lasso part of the flat art onto its own layer, fill the gap and move
// the cut-out; save; send the result to the back of the shirt; then reopen the layered
// document and check both edits survived.

type Bounds = { cx: number; cy: number; w: number; h: number; docX: number; docY: number; scaleX: number; scaleY: number };

async function bounds(page: Page): Promise<Bounds> {
  const raw = await page.getByTestId("selected-layer").getAttribute("data-bounds");
  return JSON.parse(raw!) as Bounds;
}

async function drag(page: Page, from: { x: number; y: number }, to: { x: number; y: number }) {
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(to.x, to.y, { steps: 10 });
  await page.mouse.up();
}

test("Layers: move and stretch a slogan, cut part of the art to a new layer, save, place, reopen", async ({ page, problems }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  await page.goto("/studio");
  await page.getByPlaceholder("Search the Artwork Library…").fill("Wolf");
  await page.getByRole("button", { name: "Wolf emblem" }).first().click();
  await expect(page).toHaveURL(/design=/);
  const design = new URL(page.url()).searchParams.get("design")!;
  await page.getByRole("button", { name: "Next: edit this artwork →" }).click();
  await expect(page.getByRole("tab", { name: /Edit layers/ })).toHaveAttribute("aria-selected", "true");
  const list = page.getByTestId("layers-list");
  await expect(list.locator("li")).toHaveCount(1);
  const canvas = page.getByTestId("layer-canvas").locator("canvas").last();
  const box = await settledBox(page, canvas);

  // The slogan: add it, retype it, drag it to the top.
  await page.getByRole("button", { name: "Add text" }).click();
  await page.getByLabel("Wording").fill("PR OR DIE TRYING");
  const t0 = await bounds(page);
  await drag(page, { x: box.x + t0.cx, y: box.y + t0.cy }, { x: box.x + t0.cx, y: box.y + box.height * 0.12 });
  const t1 = await bounds(page);
  expect(t1.docY).toBeLessThan(t0.docY - 100);

  // Locked by default: no side handle, so dragging the right edge moves it, unstretched.
  await expect(page.getByTestId("unlock-proportions")).not.toBeChecked();
  await drag(page, { x: box.x + t1.cx + t1.w / 2 - 2, y: box.y + t1.cy }, { x: box.x + t1.cx + t1.w / 2 + 30, y: box.y + t1.cy });
  expect((await bounds(page)).scaleX).toBeCloseTo(t1.scaleX, 3);
  await page.getByRole("button", { name: "Undo", exact: true }).click();
  await list.getByRole("button", { name: /^Text: PR OR DIE TRYING/ }).click();
  expect((await bounds(page)).docX).toBe(t1.docX);
  // Unlocked: stretch it wider only, with the right-hand side handle.
  await page.getByTestId("unlock-proportions").check();
  await drag(page, { x: box.x + t1.cx + t1.w / 2, y: box.y + t1.cy }, { x: box.x + t1.cx + t1.w / 2 + 120, y: box.y + t1.cy });
  const t2 = await bounds(page);
  expect(t2.scaleX).toBeGreaterThan(t2.scaleY * 1.2);
  expect(t2.scaleY).toBeCloseTo(t1.scaleY, 3);

  // A look at the AI tab does not throw away unsaved layer work.
  await page.getByRole("tab", { name: "Change an area with AI" }).click();
  await page.getByRole("tab", { name: /Edit layers/ }).click();
  await expect(list.locator("li")).toHaveCount(2);

  // Lasso part of the flat artwork onto its own layer, preview it, fill the gap.
  await list.getByRole("button", { name: /^Artwork v1/ }).click();
  await page.getByRole("button", { name: "Lasso → Cut to new layer" }).click();
  const z = box.width / 256;
  const loop = [
    [70, 110],
    [130, 100],
    [140, 160],
    [80, 170],
    [70, 110],
  ].map(([x, y]) => ({ x: box.x + x! * z, y: box.y + y! * z }));
  await page.mouse.move(loop[0]!.x, loop[0]!.y);
  await page.mouse.down();
  for (const p of loop.slice(1)) await page.mouse.move(p.x, p.y, { steps: 6 });
  await page.mouse.up();
  await expect(page.getByTestId("cut-preview")).toBeVisible();
  await page.getByLabel("Blend from the surrounding art").check();
  await page.getByRole("button", { name: "Cut to new layer", exact: true }).click();
  await expect(list.getByRole("button", { name: /^Cut-out 1/ })).toBeVisible();
  const c0 = await bounds(page);
  await drag(page, { x: box.x + c0.cx, y: box.y + c0.cy }, { x: box.x + c0.cx + 60 * z, y: box.y + c0.cy + 50 * z });
  const c1 = await bounds(page);
  expect(c1.docX - c0.docX).toBeGreaterThan(40);

  // Hide and show, lock and unlock: the list follows.
  await page.getByRole("button", { name: "Hide Cut-out 1" }).click();
  await page.getByRole("button", { name: "Show Cut-out 1" }).click();
  await page.getByRole("button", { name: "Lock Cut-out 1" }).click();
  await page.getByRole("button", { name: "Unlock Cut-out 1" }).click();
  await expect(list.locator("li")).toHaveCount(3);

  // Save: a new accepted version with the flattened, transparent art.
  await page.getByLabel("Layered artwork name").fill("Slogan apart");
  const saved = page.waitForResponse((r) => r.url().includes(`/api/studio/designs/${design}/layered`) && r.request().method() === "POST");
  await page.getByRole("button", { name: "Save layered artwork" }).click();
  const docId = ((await (await saved).json()) as { id: string }).id;
  await expect(page.getByTestId("layered-saved")).toContainText("Saved as v");

  // To the back of the shirt.
  await page.getByRole("link", { name: "Back of the shirt" }).click();
  await expect(page).toHaveURL(/\/showcase\?new=1&artwork=.*&side=back/);
  await expect(page.getByRole("heading", { name: "Front + Back showcase" })).toBeVisible();

  // Reopen the layered document: both edits are where they were left.
  await page.goto(`/studio?design=${design}&layered=${docId}`);
  await expect(list.locator("li")).toHaveCount(3);
  await list.getByRole("button", { name: /^Text: PR OR DIE TRYING/ }).click();
  const t3 = await bounds(page);
  expect(Math.abs(t3.docX - t2.docX)).toBeLessThanOrEqual(1);
  expect(Math.abs(t3.docY - t2.docY)).toBeLessThanOrEqual(1);
  expect(t3.scaleX).toBeCloseTo(t2.scaleX, 3);
  await expect(page.getByTestId("unlock-proportions")).toBeChecked();
  await list.getByRole("button", { name: /^Cut-out 1/ }).click();
  const c2 = await bounds(page);
  expect(Math.abs(c2.docX - c1.docX)).toBeLessThanOrEqual(1);
  expect(Math.abs(c2.docY - c1.docY)).toBeLessThanOrEqual(1);
  expect(problems).toEqual([]);
});

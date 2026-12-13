import { expect, test } from "./fixtures";

// Streetwear and tactical apparel graphics (ADR 0036) without any model call: the Tactical
// Faith Streetwear starter in Create, and the new layout and typography styles in the library.

test("start from Tactical Faith Streetwear and find the layout and typography styles", async ({ page, problems }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  await page.goto("/create");
  await page.getByTestId("starter-tactical_faith_streetwear").click();
  const editor = page.getByTestId("direction-editor");
  await expect(editor.getByLabel("Direction name")).toHaveValue("Tactical Faith Streetwear");
  await expect(editor.getByLabel("Looks to avoid")).toHaveValue(/copied brand artwork, slogans or logos/);
  await expect(editor.getByTestId("control-detail-intricate")).toHaveAttribute("aria-checked", "true");

  await page.goto("/styles");
  const browser = page.getByTestId("styles-page").getByTestId("style-browser");
  await browser.getByRole("button", { name: "Apparel layout", exact: true }).click();
  await expect(browser.getByTestId("style-card-circular_emblem")).toContainText("Circular emblem with ring text");
  await browser.getByRole("button", { name: "Typography", exact: true }).click();
  await expect(browser.getByTestId("style-card-military_stencil")).toContainText("Military stencil");
  await expect(browser.getByTestId("style-card-blackletter")).toBeVisible();
  void problems;
});

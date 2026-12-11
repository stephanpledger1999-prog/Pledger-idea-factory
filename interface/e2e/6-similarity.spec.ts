import { expect, test } from "./fixtures";

test("Settings shows the idea similarity choice; meaning needs a calibrated model", async ({ page, problems }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  const lexical = page.getByTestId("similarity-lexical");
  await expect(lexical).toContainText("in use");
  // The seed has no calibrated semantic model, so Meaning and Both can't be chosen yet.
  await expect(page.getByTestId("similarity-both").getByRole("button", { name: "Use" })).toBeDisabled();
  await expect(page.getByTestId("similarity-semantic").getByRole("button", { name: "Use" })).toBeDisabled();
  await expect(page.getByText(/hashing-v1-512/)).toBeVisible();
  void problems;
});

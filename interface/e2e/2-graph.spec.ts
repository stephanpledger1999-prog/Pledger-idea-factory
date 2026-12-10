import { expect, test } from "./fixtures";

test("Idea Graph draws ideas and their links, and shows details for a clicked idea", async ({ page, problems }) => {
  await page.goto("/graph");
  const nodes = page.getByTestId("graph-node");
  await expect(nodes.first()).toBeVisible();
  expect(await nodes.count()).toBeGreaterThanOrEqual(20);
  await nodes.first().click({ force: true });
  const neighbourhood = page.getByText("Show only its neighbourhood");
  await expect(neighbourhood).toBeVisible();
  await neighbourhood.click();
  await expect(page).toHaveURL(/focus=/);
  // Only the clicked idea and ideas up to two links away remain.
  await expect.poll(() => nodes.count()).toBeLessThan(24);
  await expect(nodes.first()).toBeVisible();
  void problems;
});

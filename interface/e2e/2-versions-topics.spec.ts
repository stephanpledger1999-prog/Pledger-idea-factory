import { expect, test } from "./fixtures";

test("an artwork shows its colour versions, which the library hides by default", async ({ page, problems }) => {
  await page.goto("/artwork");
  await expect(page.getByText("Wolf emblem", { exact: true })).toBeVisible();
  await expect(page.getByText(/Wolf emblem \(/)).toHaveCount(0);
  await page.getByText("Wolf emblem", { exact: true }).click();
  const versions = page.getByTestId("artwork-versions");
  await expect(versions).toBeVisible();
  await expect(versions.getByRole("link")).toHaveCount(2);
  await expect(versions.getByText("black and white")).toBeVisible();
  await page.getByLabel("show colour versions").check();
  await expect(page.getByText(/Wolf emblem \(/).first()).toBeVisible();
  void problems;
});

test("Art Topics ranks topics and a retired one moves to the retired list", async ({ page, problems }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  await page.goto("/topics");
  const topics = page.getByTestId("art-topic");
  await expect(topics).toHaveCount(3);
  await expect(topics.first()).toContainText("#1");
  await expect(topics.first()).toContainText("Lone wolf grind");
  const iron = topics.filter({ hasText: "Iron temple" });
  await iron.getByRole("button", { name: "Retire" }).click();
  await expect(topics).toHaveCount(2);
  await page.getByLabel("Status shown").selectOption("retired");
  await expect(topics).toHaveCount(1);
  await topics.first().getByRole("button", { name: "Bring back" }).click();
  await page.getByLabel("Status shown").selectOption("active");
  await expect(topics).toHaveCount(3);
  void problems;
});

import { PAGES, expect, test } from "./fixtures";

for (const [path, heading] of PAGES) {
  test(`${heading} page loads (${path})`, async ({ page, problems }) => {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
    await page.waitForLoadState("networkidle");
    void problems;
  });
}

test("sidebar navigation reaches every page", async ({ page, problems }) => {
  await page.goto("/");
  for (const [, heading] of PAGES.slice(1)) {
    await page.getByRole("navigation").getByRole("link", { name: heading, exact: true }).click();
    await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
  }
  void problems;
});

test("Idea Library lists the seeded ideas", async ({ page, problems }) => {
  await page.goto("/ideas");
  await expect(page.getByText(/Engraved .* #\d+/).first()).toBeVisible();
  void problems;
});

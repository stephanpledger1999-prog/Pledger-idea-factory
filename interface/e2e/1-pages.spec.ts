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

test("Brand Incubator and Activity Log render on repeated in-app navigation, Back and Forward", async ({ page, problems }) => {
  // Regression (2026-12-10): both pages sometimes showed only the sidebar and bell until a reload.
  const nav = page.getByRole("navigation");
  const shows = async (heading: string) => {
    await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
    await expect(page.locator("main")).not.toHaveText(/^\s*$/);
  };
  await page.goto("/");
  await page.waitForLoadState("networkidle"); // let the sidebar prefetch every page
  for (let i = 0; i < 3; i++) {
    for (const name of ["Brand Incubator", "Activity Log", "Idea Library", "Activity Log", "Brand Incubator"]) {
      await nav.getByRole("link", { name, exact: true }).click();
      await shows(name);
    }
  }
  for (const heading of ["Activity Log", "Idea Library", "Activity Log", "Brand Incubator"]) {
    await page.goBack();
    await shows(heading);
  }
  for (const heading of ["Activity Log", "Idea Library"]) {
    await page.goForward();
    await shows(heading);
  }
  void problems;
});

test("Idea Library lists the seeded ideas", async ({ page, problems }) => {
  await page.goto("/ideas");
  await expect(page.getByText(/Engraved .* #\d+/).first()).toBeVisible();
  void problems;
});

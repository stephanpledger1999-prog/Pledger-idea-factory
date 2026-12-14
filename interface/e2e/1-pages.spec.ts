import { PAGES, expect, navigate, test } from "./fixtures";

for (const [path, heading] of PAGES) {
  test(`${heading} page loads (${path})`, async ({ page, problems }) => {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
    await page.waitForLoadState("networkidle");
    void problems;
  });
}

test("the sidebar has six places plus Settings, and their tabs reach every page", async ({ page, problems }) => {
  await page.goto("/");
  const main = page.getByRole("navigation", { name: "Main" });
  await expect(main.getByRole("link")).toHaveText([/^Home/, /^Create/, /^Projects/, /^Brands/, /^Library/, /^Notifications/, /^Settings/]);
  for (const [path, heading, place, tab] of PAGES.slice(1)) {
    await navigate(page, place, tab);
    await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
    expect(new URL(page.url()).pathname).toBe(path);
    await expect(main.getByRole("link", { name: new RegExp(`^${place}(\\s*\\d.*)?$`) })).toHaveAttribute("aria-current", "page");
  }
  void problems;
});

test("Brand Incubator and Activity Log render on repeated in-app navigation, Back and Forward", async ({ page, problems }) => {
  // Regression (2026-12-10): both pages sometimes showed only the sidebar and bell until a reload.
  const go: Record<string, [place: string, placeHeading: string, tab: string]> = {
    "Brand Incubator": ["Library", "Library", "Brands"],
    "Activity Log": ["Settings", "Settings", "Activity log"],
    "Idea Library": ["Library", "Library", "Ideas"],
  };
  const shows = async (heading: string) => {
    await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
    await expect(page.locator("main")).not.toHaveText(/^\s*$/);
  };
  const history: string[] = ["Home"];
  await page.goto("/");
  await page.waitForLoadState("networkidle"); // let the sidebar prefetch every page
  for (let i = 0; i < 2; i++) {
    for (const name of ["Brand Incubator", "Activity Log", "Idea Library", "Activity Log", "Brand Incubator"]) {
      const [place, placeHeading, tab] = go[name]!;
      await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: new RegExp(`^${place}(\\s*\\d.*)?$`) }).click();
      await shows(placeHeading);
      await page.getByTestId("section-tabs").getByRole("link", { name: new RegExp(`^${tab}(\\s*\\d.*)?$`) }).click();
      await shows(name);
      history.push(placeHeading, name);
    }
  }
  const back = history.slice(-7, -1).reverse();
  for (const heading of back) {
    await page.goBack();
    await shows(heading);
  }
  for (const heading of back.reverse().slice(1, 4)) {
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

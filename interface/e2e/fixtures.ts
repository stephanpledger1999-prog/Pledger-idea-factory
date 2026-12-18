import { test as base, expect, type Locator, type Page } from "@playwright/test";

// Fails a test when the page throws or any API call answers with an error status.
export const test = base.extend<{ problems: string[] }>({
  problems: async ({ page }, use) => {
    const problems: string[] = [];
    page.on("pageerror", (e) => problems.push(`page error: ${e.message}`));
    page.on("response", (r) => {
      if (r.url().includes("/api/") && r.status() >= 400) problems.push(`${r.status()} ${r.request().method()} ${r.url()}`);
      // Navigation segment files (Next 16 prefetch). A 404 here left pages blank until a reload.
      if (/\/__next\.[^/]*\.txt/.test(r.url()) && r.status() >= 400) problems.push(`${r.status()} ${r.url()}`);
    });
    await use(problems);
    expect(problems, "no page errors or failed API calls").toEqual([]);
  },
});

export { expect };

/** Every page: path, its heading, and how to reach it: the sidebar place, then the place's tab. */
export const PAGES: [path: string, heading: string, place: string, tab: string | null][] = [
  ["/", "Home", "Home", null],
  ["/create", "Create", "Create", "Start something new"],
  ["/generate", "Runs and all controls", "Create", "Runs and all controls"],
  ["/concepts", "Concept boards", "Create", "Concept boards"],
  ["/projects", "Projects", "Projects", "All projects"],
  ["/library", "Library", "Library", "Overview"],
  ["/artwork", "Artwork", "Library", "Artwork"],
  ["/studio", "Edit artwork", "Library", "Artwork being edited"],
  ["/ideas", "Idea Library", "Library", "Ideas"],
  ["/review", "Review Queue", "Library", "Ideas to review"],
  ["/brands", "Brand Incubator", "Library", "Brands"],
  ["/universes", "Universes", "Library", "Universes"],
  ["/topics", "Art Topics", "Library", "Art topics"],
  ["/themes", "Categories", "Library", "Categories"],
  ["/graph", "Idea Graph", "Library", "Idea map"],
  ["/benchmark", "Design benchmark", "Library", "Design benchmark"],
  ["/knowledge", "Art knowledge", "Library", "Art knowledge"],
  ["/styles", "Visual styles", "Library", "Visual styles"],
  ["/notifications", "Notification Center", "Notifications", null],
  ["/settings", "Settings", "Settings", "General"],
  ["/control", "Factory controls", "Settings", "Factory controls and scheduler"],
  ["/execution", "AI Execution", "Settings", "AI providers"],
  ["/budgets", "Budgets", "Settings", "Budgets"],
  ["/equipment", "Equipment", "Settings", "Equipment"],
  ["/exclusions", "Exclusions", "Settings", "Exclusions"],
  ["/logs", "Activity Log", "Settings", "Activity log"],
];

/** Go somewhere the way a person would: sidebar place, then the tab on top of the page. */
export async function navigate(page: import("@playwright/test").Page, place: string, tab: string | null) {
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: new RegExp(`^${place}(\\s*\\d.*)?$`) }).click();
  if (tab) await page.getByTestId("section-tabs").getByRole("link", { name: new RegExp(`^${tab}(\\s*\\d.*)?$`) }).click();
}

/** A locator's box once the page has stopped moving (counts and headers load late). */
export async function settledBox(page: Page, locator: Locator) {
  // Centre it, so strokes near its lower edge are not below the window.
  await locator.evaluate((el) => el.scrollIntoView({ block: "center" }));
  let box = (await locator.boundingBox())!;
  await expect(async () => {
    const before = box;
    await page.waitForTimeout(250);
    box = (await locator.boundingBox())!;
    expect(box).toEqual(before);
  }).toPass();
  return box;
}

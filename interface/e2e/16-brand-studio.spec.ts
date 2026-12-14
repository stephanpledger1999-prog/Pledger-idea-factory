import { expect, test } from "./fixtures";

// Brand Studio (ADR 0037): make a brand by hand and manage it, without any model call.
const PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAAAmUlEQVR4nO3QQRHAIADAMMAkqvCCwyEjjzUKep337G/82NIBWgN0gNYAHaA1QAdoDdABWgN0gNYAHaA1QAdoDdABWgN0gNYAHaA1QAdoDdABWgN0gNYAHaA1QAdoDdABWgN0gNYAHaA1QAdoDdABWgN0gNYAHaA1QAdoDdABWgN0gNYAHaA1QAdoDdABWgN0gNYAHaA1QAdoD7jQAxMEIELuAAAAAElFTkSuQmCC",
  "base64",
);
const DARK = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAAAl0lEQVR4nO3QQREAIAzAMEDD/FsFGXnQKOh1z8xdHzs6QGuADtAaoAO0BugArQE6QGuADtAaoAO0BugArQE6QGuADtAaoAO0BugArQE6QGuADtAaoAO0BugArQE6QGuADtAaoAO0BugArQE6QGuADtAaoAO0BugArQE6QGuADtAaoAO0BugArQE6QGuADtAaoAO0BugA7QFgHQG7W5cBuAAAAABJRU5ErkJggg==",
  "base64",
);
const IVORY = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAAAmklEQVR4nO3QMRHAIADAQMC/QmYGXBQZPzSvIJd5z/7Gjy0doDVAB2gN0AFaA3SA1gAdoDVAB2gN0AFaA3SA1gAdoDVAB2gN0AFaA3SA1gAdoDVAB2gN0AFaA3SA1gAdoDVAB2gN0AFaA3SA1gAdoDVAB2gN0AFaA3SA1gAdoDVAB2gN0AFaA3SA1gAdoDVAB2gN0AFaA3SA9gB+7AQl+jHsQAAAAABJRU5ErkJggg==",
  "base64",
);

test("brand studio: create, identity versions and locks, assets, artwork, collections, trash", async ({ page, problems }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  await page.goto("/brand-studio");
  await expect(page.getByRole("heading", { level: 1, name: "Brand Studio" })).toBeVisible();

  // Create by hand.
  await page.getByRole("button", { name: "+ Create a brand" }).click();
  await page.getByLabel("Brand name").fill("Marble Oath");
  await page.getByLabel("Slogan").fill("Carry it anyway");
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Marble Oath" })).toBeVisible();
  const brandUrl = page.url();

  // A second brand with the same name is caught before it is made.
  await page.goto("/brand-studio");
  await page.getByRole("button", { name: "+ Create a brand" }).click();
  await page.getByLabel("Brand name").fill("marble  oath");
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await expect(page.getByTestId("brand-exists")).toContainText("already exists");
  await page.goto(brandUrl);

  // Identity: edit the slogan (a new version), lock it, restore the first version.
  await page.getByTestId("tab-identity").click();
  const slogan = page.getByTestId("section-slogan");
  await expect(slogan).toContainText("Carry it anyway");
  await slogan.getByRole("button", { name: "Edit" }).click();
  await slogan.getByLabel("Slogan").fill("Every crack is a chapter");
  await slogan.getByRole("button", { name: "Save as new version" }).click();
  await expect(slogan).toContainText("Every crack is a chapter");
  await expect(slogan).toContainText("v2");
  await slogan.getByRole("button", { name: "Lock" }).click();
  await expect(slogan).toContainText("Locked");

  // Logos & Assets: upload a primary logo; it becomes the official version.
  await page.getByTestId("tab-assets").click();
  await page.getByTestId("asset-file").setInputFiles({ name: "oath-logo.png", mimeType: "image/png", buffer: PNG });
  const logo = page.getByTestId("asset-primary_logo");
  await expect(logo).toContainText("oath-logo");
  await expect(logo).toContainText("Official v1");

  // Artwork: upload two pieces, feature both with bulk select.
  await page.getByTestId("tab-artwork").click();
  await page.getByRole("button", { name: "+ Upload artwork" }).click();
  await page.getByTestId("brand-artwork-file").setInputFiles([
    { name: "Chapter one.png", mimeType: "image/png", buffer: DARK },
    { name: "Chapter two.png", mimeType: "image/png", buffer: IVORY },
  ]);
  await expect(page.getByTestId("brand-artwork")).toHaveCount(2);
  await page.getByRole("button", { name: "Select all" }).click();
  await page.getByTestId("bulk-bar").getByRole("button", { name: "Feature" }).click();
  await expect(page.getByTestId("brand-artwork").filter({ hasText: "Featured" })).toHaveCount(2);

  // Collections: make one and copy a piece into it from the context menu.
  await page.getByTestId("tab-collections").click();
  await page.getByPlaceholder("Name, e.g. Chapter II: Heartbreak").fill("Chapter I");
  await page.getByRole("button", { name: "+ Create collection" }).click();
  await expect(page.getByTestId("brand-collection")).toContainText("Chapter I");
  await page.getByTestId("tab-artwork").click();
  await page.getByTestId("brand-artwork").first().getByRole("button", { name: "More" }).click();
  await page.getByTestId("artwork-menu").getByRole("button", { name: "Add to Chapter I" }).click();
  await page.getByTestId("tab-collections").click();
  await expect(page.getByTestId("brand-collection")).toContainText("1 artwork");

  // Remove a piece from the brand: it goes to the trash and comes back.
  await page.getByTestId("tab-artwork").click();
  await page.getByTestId("brand-artwork").first().getByRole("button", { name: "More" }).click();
  await page.getByTestId("artwork-menu").getByRole("button", { name: /Remove from the brand/ }).click();
  await expect(page.getByTestId("brand-artwork")).toHaveCount(1);
  await page.getByTestId("tab-settings").click();
  const trash = page.getByTestId("trash-list");
  await expect(trash).toContainText("Chapter");
  await trash.getByRole("button", { name: "Restore" }).first().click();
  await page.getByTestId("tab-artwork").click();
  await expect(page.getByTestId("brand-artwork")).toHaveCount(2);

  // Develop a piece: the review shows what is kept (the official logo) before anything runs.
  await page.getByTestId("brand-artwork").first().getByRole("button", { name: "More" }).click();
  await page.getByTestId("artwork-menu").getByRole("button", { name: /Develop for the brand/ }).click();
  await page.getByTestId("develop-panel").getByRole("button", { name: /Review/ }).click();
  await expect(page.getByTestId("develop-review")).toContainText("oath-logo");
  await expect(page.getByTestId("develop-instruction")).toContainText("draw no words");

  // Print layout: the official logo is its own layer and its pixels are unchanged.
  await page.getByTestId("brand-artwork").first().getByRole("button", { name: "More" }).click();
  await page.getByTestId("artwork-menu").getByRole("button", { name: /Make print layout/ }).click();
  await page.getByTestId("print-layout").getByRole("button", { name: "Make front print" }).click();
  await expect(page.getByTestId("layout-front")).toContainText("pixels unchanged");
  await expect(page.getByTestId("layout-front")).toContainText("never redrawn");

  // The brief the AI gets carries the locked slogan; history lists the changes.
  await page.getByTestId("tab-settings").click();
  await page.getByRole("button", { name: "Show the brief" }).click();
  await expect(page.getByTestId("brand-guidance")).toContainText("Every crack is a chapter");
  await page.getByTestId("tab-history").click();
  await expect(page.getByTestId("brand-history")).toContainText("Brand created");
  await expect(page.getByTestId("brand-history")).toContainText("Identity edited");
  void problems;
});

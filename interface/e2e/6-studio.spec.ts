import { expect, test } from "./fixtures";

// The Studio workspace without any model call: start a design from library art, add an
// uploaded reference with a role and strength, preview a refine pass (Keep / Change / Avoid,
// palette) with the capability table, and make a tee back layout locally.
test("Studio: design from artwork, reference, instruction preview and a tee layout", async ({ page, problems }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  await page.goto("/studio");
  await expect(page.getByRole("heading", { level: 1, name: "Edit artwork" })).toBeVisible();
  await page.getByPlaceholder("Search the Artwork Library…").fill("Wolf");
  await page.getByRole("button", { name: "Wolf emblem" }).first().click();
  await expect(page).toHaveURL(/design=/);
  await expect(page.getByRole("button", { name: "1. Choose artwork" })).toBeVisible();
  await page.getByText("Advanced: change the whole image").click();

  // Three panels: original + references + versions, the preview, the controls.
  await expect(page.getByRole("heading", { name: "Original artwork" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Version 1", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Lead design" })).toBeDisabled();
  for (const name of ["Generate from brief", "Refine this version", "Create variations", "Apply to product"]) {
    await expect(page.getByRole("button", { name })).toBeVisible();
  }

  // An uploaded reference with a role and strength.
  await page.getByLabel("Role of the new reference").selectOption("palette");
  const png = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAFUlEQVR4nGN8//IOAzbAhFV00EoAAB5xAsSfIbZOAAAAAElFTkSuQmCC", "base64");
  await page.locator('input[type="file"]').setInputFiles({ name: "chalk.png", mimeType: "image/png", buffer: png });
  await expect(page.getByLabel("Reference role")).toHaveValue("palette");

  // Preview the refine instruction before anything is generated.
  await page.getByRole("button", { name: "Refine this version" }).click();
  await expect(page.getByRole("button", { name: "Refine", exact: true })).toBeDisabled();
  await page.getByPlaceholder("e.g. the bowed barbell and the chalk cloud").fill("the wolf silhouette");
  await page.getByPlaceholder("e.g. the typography: heavier, condensed").fill("the lettering");
  await page.getByRole("button", { name: "Preview instructions" }).click();
  const preview = page.getByText("Instructions to be sent (1)");
  await expect(preview).toBeVisible();
  await expect(page.getByText(/KEEP exactly as they are: the wolf silhouette\./)).toBeVisible();
  await expect(page.getByText(/Image 2 is a reference/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Refine", exact: true })).toBeEnabled();
  await page.getByText("What this model takes directly, and what goes into the prompt").click();
  await expect(page.getByText("Not supported")).toBeVisible();
  // Editing a control clears the preview: it always matches what will be sent.
  await page.getByPlaceholder("e.g. gradients, drop shadows").fill("gradients");
  await expect(preview).toHaveCount(0);

  // A tee back layout, made locally from version 1.
  await page.getByRole("button", { name: "Apply to product" }).click();
  await expect(page.getByText("Dimensions and placement", { exact: true })).toBeVisible();
  await expect(page.getByText(/Print area 12 x 16 in/)).toBeVisible();
  await page.getByRole("button", { name: "Create t-shirt layout" }).click();
  await expect(page.getByRole("heading", { name: "Product layouts" })).toBeVisible();
  await expect(page.getByAltText("production file")).toBeVisible();
  void problems;
});

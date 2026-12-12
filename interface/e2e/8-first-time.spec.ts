import { expect, test, settledBox } from "./fixtures";

const H = { "X-Factory-Client": "command-center", "Content-Type": "application/json" };

// A first-time user, from Home, without knowing how the factory works: open a project,
// choose its artwork, edit one part, place it on a tee, save and reopen the layout; then
// start a business idea on a saved equipment preset from Create. No model is called: the
// edit's instruction is previewed, not run, and Generate is checked, not pressed.

test("Home → project → edit part of the artwork → place on a tee → save → reopen from the project", async ({ page, request, problems }) => {
  const art = (await (await request.get("/api/artwork", { params: { q: "Wolf emblem", limit: 1 } })).json()).items[0];
  const made = await request.post("/api/projects", {
    headers: H,
    data: { actor: "Stephan", name: "First-time tees", kind: "project", items: [{ kind: "artwork", id: art.id }] },
  });
  expect(made.ok()).toBeTruthy();

  await page.goto("/");
  await page.locator("aside select").selectOption("Stephan");
  await expect(page.getByRole("heading", { level: 1, name: "Home" })).toBeVisible();
  for (const action of ["home-make-artwork", "home-generate-ideas", "home-continue-project"]) await expect(page.getByTestId(action)).toBeVisible();
  await expect(page.getByTestId("recent-work")).toContainText("First-time tees");

  await page.getByTestId("home-continue-project").getByRole("link", { name: "First-time tees" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "First-time tees" })).toBeVisible();
  const tile = page.getByTestId("project-artwork").filter({ hasText: "Wolf emblem" });
  await tile.getByRole("link", { name: "Edit artwork" }).click();

  // Straight into Edit: select one part and say what should change.
  await expect(page.getByRole("button", { name: "2. Edit artwork" })).toHaveAttribute("aria-current", "step");
  await page.getByRole("tab", { name: "Change an area with AI" }).click();
  const canvas = page.getByTestId("selection-canvas");
  const box = await settledBox(page, canvas);
  await page.mouse.move(box.x + box.width * 0.35, box.y + box.height * 0.6);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * 0.65, box.y + box.height * 0.6, { steps: 6 });
  await page.mouse.up();
  await expect(page.getByTestId("selection-share")).toHaveText(/% of the image selected/);
  await page.getByLabel("What should change here?").fill("deep navy triangle");
  await expect(page.getByRole("button", { name: "Make the edit" })).toBeEnabled();

  // Place it on a tee and save.
  await page.getByRole("button", { name: "Next: place on product →" }).click();
  await page.getByRole("button", { name: "T-shirt back print" }).click();
  await page.getByLabel("Layout name").fill("First tee");
  await page.getByRole("button", { name: "Save layout" }).click();
  await expect(page.getByTestId("saved-layout").filter({ hasText: "First tee" })).toBeVisible();

  // Back to the project: the layout is there with the artwork, and reopens.
  await page.getByTestId("back-to-project").click();
  const layout = page.getByTestId("project-layout").filter({ hasText: "First tee" });
  await expect(layout).toBeVisible();
  await layout.click();
  await expect(page.getByRole("button", { name: "3. Place on product" })).toHaveAttribute("aria-current", "step");
  await expect(page.getByLabel("Layout name")).toHaveValue("First tee");
  await expect(page.getByRole("button", { name: "Save changes" })).toBeVisible();
  void problems;
});

test("artwork offers Edit, Place on product and Add to project", async ({ page, problems }) => {
  await page.goto("/");
  await page.locator("aside select").selectOption("Stephan");
  await page.goto("/artwork");
  await page.getByText("Wolf emblem", { exact: true }).click();
  const actions = page.getByTestId("artwork-actions");
  await expect(actions.getByRole("link", { name: "Edit artwork" })).toBeVisible();
  await expect(actions.getByRole("link", { name: "Place on product" })).toBeVisible();
  await actions.getByRole("button", { name: "Add to project" }).click();
  const add = page.getByTestId("add-to-project");
  await add.getByLabel("Project to add to").selectOption("new");
  await add.getByLabel("New project name").fill("Added from artwork");
  await add.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByTestId("added-to-project")).toContainText("Added from artwork");
  void problems;
});

test("Create: a business idea on a saved equipment preset shows what is in effect beside Generate", async ({ page, request, problems }) => {
  const eq = await (await request.get("/api/equipment")).json();
  const model = eq.models.find((m: { name: string }) => m.name === "xTool P2S 55W");
  const preset = await request.post("/api/equipment/presets", {
    headers: H,
    data: { actor: "Stephan", name: "Planned laser e2e", selection: { strategy: "individual", strict: false, plan_manufacturing: true, picks: [{ kind: "model", ref: model.id, state: "include" }] } },
  });
  expect(preset.ok()).toBeTruthy();

  await page.goto("/");
  await page.locator("aside select").selectOption("Stephan");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: /^Create/ }).click();
  // Create opens on saved creative directions; the four plain choices are one click away.
  await page.getByTestId("start-from-scratch").click();
  await expect(page.getByText("Choose one of the four above")).toBeVisible();
  await page.getByTestId("make-business").click();
  // Only what a business idea needs; the rest is under Advanced.
  await expect(page.getByTestId("create-advanced")).toHaveCount(0);
  await expect(page.getByLabel("Style")).toHaveCount(0);
  await page.getByLabel("Equipment for the business ideas").selectOption({ label: "Planned laser e2e" });
  await page.getByLabel("Describe what you want").fill("things to sell at local markets");
  await expect(page.getByTestId("in-effect")).toContainText("Made for the “Planned laser e2e” equipment: xTool P2S 55W");
  await expect(page.getByRole("button", { name: "Generate 4 business ideas" })).toBeEnabled();
  await page.getByText("Advanced: equipment").click();
  await expect(page.getByTestId("create-advanced").getByTestId("equipment-selection")).toBeVisible();
  void problems;
});

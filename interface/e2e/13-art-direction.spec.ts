import { expect, test } from "./fixtures";

// Art direction settings (ADR 0033), without any model call: the six settings with pictures,
// references with the traits a person likes, direction-scoped feedback, the matching front
// emblem and the type-behind-art try-on. Uses the Anime Gym Streetwear direction saved by
// 11-directions and the seeded run.
const RUN = "00000000-0000-4000-8000-0000000000e2"; // seeded by factory/tests/e2e_seed.py
const PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==", "base64");

test("set the look with pictures, mark what you like on a reference, and save it", async ({ page, problems }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  await page.goto("/create");
  const card = page.getByTestId("direction-picker").locator("div").filter({ has: page.getByTestId("direction-card").filter({ hasText: "Anime Gym Streetwear" }) }).first();
  await expect(card).toContainText("Look: Symbolic");
  await card.getByRole("button", { name: "Edit" }).click();
  const editor = page.getByTestId("direction-editor");
  await expect(editor.getByTestId("apply-starter")).toBeVisible();
  const look = editor.getByTestId("look-and-feel");
  // Every choice has a picture and plain words.
  await expect(look.getByTestId("control-interpretation-symbolic")).toHaveAttribute("aria-checked", "true");
  await expect(look.getByTestId("control-interpretation-symbolic").locator("svg")).toBeVisible();
  await look.getByTestId("control-gym_imagery-none").click();
  await expect(look).toContainText("No equipment or gyms");
  await expect(editor.getByLabel("Audience")).toHaveValue(/train seriously/);
  await expect(editor.getByLabel("Slogan layout")).toHaveValue("behind");

  // Upload a reference and say what you like about it.
  await editor.getByTestId("reference-upload").setInputFiles({ name: "ink.png", mimeType: "image/png", buffer: PNG });
  const trait = editor.getByTestId("reference-trait");
  await expect(trait).toHaveCount(1);
  await expect(trait).toContainText("(your upload)");
  await trait.getByRole("button", { name: "Texture" }).click();
  await trait.getByRole("button", { name: "Mood" }).click();
  await expect(editor.getByRole("button", { name: "Learn from these references" })).toBeEnabled();
  await editor.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByTestId("direction-card").filter({ hasText: "Anime Gym Streetwear" })).toBeVisible();
  await expect(card).toContainText("Gym imagery none");
  void problems;
});

test("change the look for one batch, give direction feedback, make an emblem and try type behind art", async ({ page, problems }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  await page.goto("/create");
  await page.getByTestId("direction-card").filter({ hasText: "Anime Gym Streetwear" }).click();
  await expect(page).toHaveURL(/direction=/);
  const direction = new URL(page.url()).searchParams.get("direction");
  await page.goto(`/create?direction=${direction}&run=${RUN}`);
  const summary = page.getByLabel("Summary of the brief");
  await expect(summary).toHaveValue(/Look: Symbolic/);

  // This batch only: abstract. The direction keeps its own look.
  const batch = page.getByTestId("batch-look");
  await batch.getByRole("button", { name: /Look/ }).click();
  await batch.getByTestId("control-interpretation-abstract").click();
  await expect(batch).toContainText("this batch only");
  await expect(summary).toHaveValue(/Look: Abstract/);

  // Direction-scoped feedback from the "More feedback" row.
  const result = page.getByTestId("result-card").filter({ hasText: "Wolf emblem" });
  await expect(page.getByRole("radio", { name: "“Anime Gym Streetwear”" })).toBeChecked();
  await result.getByRole("button", { name: "More feedback…" }).click();
  await result.getByRole("button", { name: "Too much gym imagery" }).click();
  await expect(result.getByRole("button", { name: "Too much gym imagery" })).toHaveAttribute("aria-pressed", "true");
  await result.getByRole("button", { name: "Too literal" }).click();
  await expect(result.getByRole("button", { name: "Too literal" })).toHaveAttribute("aria-pressed", "true");

  // The try-on sets the slogan big behind the art, as the direction asks.
  await expect(result.getByTestId("try-on")).toHaveAttribute("href", /headline_layout=behind/);

  // A matching front emblem for this back piece: the next batch's brief says so, and what
  // was learned from the feedback is shown with it.
  await result.getByTestId("make-emblem").click();
  await expect(page.getByTestId("carry")).toContainText("front chest emblems");
  await expect(summary).toHaveValue(/small front chest emblems/);
  await expect(page.getByTestId("learned-feedback")).toContainText("Too literal");
  await expect(page.getByTestId("learned-feedback")).toContainText("This direction");

  await page.goto("/settings");
  const learned = page.getByTestId("learned-preferences");
  await expect(learned).toContainText("Too much gym imagery");
  await expect(learned).toContainText("Anime Gym Streetwear");
  void problems;
});

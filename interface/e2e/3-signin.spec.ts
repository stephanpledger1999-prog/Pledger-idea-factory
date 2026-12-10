import { expect, test } from "./fixtures";

const PASS = "gold and charcoal";

// Runs last: it turns sign-in on, then removes the passphrase so sign-in is off again.
test("sign-in: set a passphrase, sign out, reject a wrong one, sign in, turn it off", async ({ page }) => {
  const failures: string[] = [];
  page.on("pageerror", (e) => failures.push(e.message));
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  await page.getByPlaceholder(/^New passphrase/).fill(PASS);
  await page.getByPlaceholder("Type it again").fill(PASS);
  await page.getByRole("button", { name: "Set passphrase and turn sign-in on" }).click();
  await expect(page.getByText("Signed in as")).toBeVisible();

  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  const password = page.getByLabel("Passphrase", { exact: true });
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
  // While signed out the data API refuses requests.
  expect((await page.request.get("/api/status")).status()).toBe(401);

  await password.fill("not the passphrase");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText(/don't match/)).toBeVisible();

  await password.fill(PASS);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Signed in as")).toBeVisible();

  await page.goto("/settings");
  const remove = page.locator("form").filter({ hasText: "Remove my passphrase" });
  await remove.getByPlaceholder("Current passphrase").fill(PASS);
  await remove.getByRole("button", { name: "Remove my passphrase" }).click();
  await expect(page.getByText("Signed in as")).toHaveCount(0);
  expect((await page.request.get("/api/auth/status")).ok()).toBe(true);
  expect(((await (await page.request.get("/api/auth/status")).json()) as { enabled: boolean }).enabled).toBe(false);
  expect(failures).toEqual([]);
});

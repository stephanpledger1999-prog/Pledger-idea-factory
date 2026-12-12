import { expect, test } from "./fixtures";

test("Settings > AI providers: adjust how much of the Claude plan the factory may use", async ({ page, problems }) => {
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  await page.goto("/execution");
  const share = page.getByTestId("claude-share");
  const five = share.getByTestId("share-five-hour");
  await expect(five).toHaveValue(/^\d+$/);
  const before = await five.inputValue();
  const next = before === "80" ? "75" : "80";
  await five.fill("99");
  await expect(share.getByText("Pick 10% to 95%.")).toBeVisible();
  await expect(share.getByRole("button", { name: "Save shares" })).toBeDisabled();
  await five.fill(next);
  await share.getByRole("button", { name: "Save shares" }).click();
  await page.reload();
  await expect(page.getByTestId("share-five-hour")).toHaveValue(next);
  void problems;
});

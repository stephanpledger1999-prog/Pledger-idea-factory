import { readFileSync } from "node:fs";
import type { Download, Page } from "@playwright/test";
import { expect, test } from "./fixtures";

// Artwork Color (ADR 0029) without any model call: white ink on the washed black tee and
// black ink on the washed gray tee, per side or both, saved as a colorway, with the
// exported print files checked pixel by pixel against the ink and against the saved files.

type Stats = { solid: number; offInk: number; w: number; h: number };

async function inkStats(page: Page, url: string, ink: number): Promise<Stats> {
  return page.evaluate(
    async ([u, v]) => {
      const img = new Image();
      img.src = u as string;
      await img.decode();
      const c = document.createElement("canvas");
      c.width = img.naturalWidth;
      c.height = img.naturalHeight;
      const x = c.getContext("2d")!;
      x.drawImage(img, 0, 0);
      const d = x.getImageData(0, 0, c.width, c.height).data;
      let solid = 0;
      let offInk = 0;
      for (let i = 0; i < d.length; i += 4) {
        if (d[i + 3]! < 32) continue;
        solid++;
        if (Math.max(Math.abs(d[i]! - (v as number)), Math.abs(d[i + 1]! - (v as number)), Math.abs(d[i + 2]! - (v as number))) > 6) offInk++;
      }
      return { solid, offInk, w: c.width, h: c.height };
    },
    [url, ink] as const,
  );
}

async function samePixels(page: Page, a: string, b: string): Promise<number> {
  return page.evaluate(
    async ([ua, ub]) => {
      const read = async (u: string) => {
        const img = new Image();
        img.src = u;
        await img.decode();
        const c = document.createElement("canvas");
        c.width = img.naturalWidth;
        c.height = img.naturalHeight;
        const x = c.getContext("2d")!;
        x.drawImage(img, 0, 0);
        return x.getImageData(0, 0, c.width, c.height).data;
      };
      const [da, db] = [await read(ua as string), await read(ub as string)];
      if (da.length !== db.length) return -1;
      let diff = 0;
      for (let i = 0; i < da.length; i++) if (Math.abs(da[i]! - db[i]!) > 1) diff++;
      return diff;
    },
    [a, b] as const,
  );
}

/** The download as a data URL, after checking it says 300 dpi (pHYs, pixels per metre). */
const asDataUrl = async (d: Download) => {
  const buf = readFileSync((await d.path())!);
  const at = buf.indexOf("pHYs");
  expect(at, "print file carries its resolution").toBeGreaterThan(0);
  expect(Math.round(buf.readUInt32BE(at + 4) * 0.0254)).toBe(300);
  return `data:image/png;base64,${buf.toString("base64")}`;
};

async function exportBoth(page: Page): Promise<Record<string, string>> {
  const out: Record<string, string> = {};
  const got = new Promise<void>((resolve) => {
    page.on("download", async (d) => {
      out[d.suggestedFilename().includes("-front-") ? "front" : "back"] = await asDataUrl(d);
      if (out.front && out.back) resolve();
    });
  });
  await page.getByRole("button", { name: "Download print files" }).click();
  await got;
  return out;
}

test("Artwork Color: white ink on washed black, black ink on washed gray, colorways, matching print files", async ({ page, problems }) => {
  test.setTimeout(240_000);
  await page.goto("/settings");
  await page.locator("aside select").selectOption("Stephan");
  await page.goto("/showcase?new=1");

  await page.getByTestId("color-washed_black").click();
  await page.getByRole("button", { name: "Next: front artwork" }).click();
  await page.getByRole("button", { name: /Wolf emblem/ }).first().click();
  await page.getByRole("button", { name: "Next: back artwork" }).click();
  await page.getByRole("button", { name: /Wolf emblem/ }).first().click();
  await page.getByLabel("Headline lettering").fill("PACK");
  await page.getByRole("button", { name: "Next: adjust placement" }).click();

  // white ink on both sides; the editor shows the inked art, the shirt stays washed black
  await page.getByTestId("ink-scope-both").click();
  await page.getByTestId("ink-white_ink").click();
  await expect(page.getByTestId("ink-status")).toContainText(/Front: White Ink on light parts · Back: White Ink on light parts/);
  await expect(page.getByTestId("layer-front-art").locator("image")).toHaveAttribute("href", /^data:image\/png/);
  await expect(page.getByTestId("layer-back-text").locator("text")).toHaveAttribute("fill", "#ffffff");
  await expect(page.getByRole("button", { name: "Washed black" })).toHaveAttribute("aria-pressed", "true");
  await page.getByTestId("view-preview").click();
  await expect(page.getByTestId("showcase-preview")).toBeVisible({ timeout: 60_000 });

  const white = await exportBoth(page);
  for (const s of ["front", "back"]) {
    const st = await inkStats(page, white[s]!, 255);
    expect(st.solid, `${s} has print`).toBeGreaterThan(1000);
    expect(st.offInk, `${s} is white only`).toBe(0);
  }

  // save, then the stored print files are the exported ones
  await page.getByRole("button", { name: "Next: preview" }).click();
  await page.getByRole("button", { name: "Next: save" }).click();
  await page.getByLabel("Showcase name").fill("Pack white ink");
  await page.getByRole("button", { name: "Save showcase" }).click();
  await expect(page.getByTestId("saved-files")).toContainText("Back print file", { timeout: 90_000 });
  const frontHref = await page.getByTestId("saved-files").getByRole("link", { name: /Front print file/ }).getAttribute("href");
  expect(await samePixels(page, white.front!, frontHref!)).toBe(0);

  // a reusable colorway
  await page.getByLabel("Colorway name").fill("Night white");
  await page.getByRole("button", { name: "Save colorway" }).click();
  await expect(page.getByTestId("colorways")).toContainText("Night white");

  // black ink on washed gray: front only first (back keeps white), then both
  await page.getByRole("button", { name: "Gray", exact: true }).click();
  await page.getByTestId("ink-scope-front").click();
  await page.getByTestId("ink-black_ink").click();
  await expect(page.getByTestId("ink-status")).toContainText(/Front: Black Ink on dark parts · Back: White Ink on light parts/);
  await page.getByTestId("ink-scope-both").click();
  await page.getByTestId("ink-black_ink").click();
  await expect(page.getByTestId("ink-status")).toContainText(/Front: Black Ink on dark parts · Back: Black Ink on dark parts/);
  // art drawn for a dark shirt: put the back's black ink on its light parts instead
  await page.getByTestId("ink-scope-back").click();
  await page.getByRole("button", { name: "light parts" }).click();
  await expect(page.getByTestId("ink-status")).toContainText(/Back: Black Ink on light parts/);
  const black = await exportBoth(page);
  for (const s of ["front", "back"]) {
    const st = await inkStats(page, black[s]!, 0);
    expect(st.solid, `${s} has print`).toBeGreaterThan(1000);
    expect(st.offInk, `${s} is black only`).toBe(0);
  }
  await page.getByRole("button", { name: "Save as new" }).click();
  await expect(page).toHaveURL(/showcase\?id=/);
  await expect(page.getByTestId("ink-status")).toContainText(/Front: Black Ink on dark parts · Back: Black Ink on light parts/, { timeout: 90_000 });

  // the saved colorway brings back white ink on washed black
  await page.getByTestId("colorways").getByRole("button", { name: "Use" }).first().click();
  await expect(page.getByTestId("ink-status")).toContainText(/Front: White Ink on light parts · Back: White Ink on light parts/);
  await expect(page.getByRole("button", { name: "Washed black" })).toHaveAttribute("aria-pressed", "true");
  expect(problems).toEqual([]);
});

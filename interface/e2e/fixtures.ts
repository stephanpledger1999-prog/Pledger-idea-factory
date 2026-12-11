import { test as base, expect } from "@playwright/test";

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

export const PAGES: [path: string, heading: string][] = [
  ["/", "Command Center"],
  ["/ideas", "Idea Library"],
  ["/themes", "Categories"],
  ["/graph", "Idea Graph"],
  ["/review", "Review Queue"],
  ["/generate", "Generation Control Center"],
  ["/projects", "Creative Projects"],
  ["/artwork", "Artwork Library"],
  ["/topics", "Art Topics"],
  ["/studio", "Creative Studio"],
  ["/brands", "Brand Incubator"],
  ["/universes", "Universes"],
  ["/equipment", "Equipment"],
  ["/exclusions", "Exclusions"],
  ["/execution", "AI Execution"],
  ["/budgets", "Budgets"],
  ["/logs", "Activity Log"],
  ["/settings", "Settings"],
];

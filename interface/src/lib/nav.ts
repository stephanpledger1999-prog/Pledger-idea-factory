/**
 * The app's navigation: five main places plus Settings. Every older page still exists and
 * belongs to one of them, so a link from anywhere lands in a place the sidebar highlights,
 * with the place's own tabs on top.
 */

export type NavTab = { href: string; label: string; counters?: string[] };
export type NavSection = {
  key: string;
  href: string;
  label: string;
  hint: string;
  /** Path prefixes that belong to this place. */
  paths: string[];
  tabs?: NavTab[];
  /** Counters (migration 0015 sections) that make up the badge. */
  counters?: string[];
};

export const SECTIONS: NavSection[] = [
  { key: "home", href: "/", label: "Home", hint: "Start here", paths: [] },
  {
    key: "create",
    href: "/create",
    label: "Create",
    hint: "Make artwork, product designs, collections or business ideas",
    paths: ["/create", "/generate", "/concepts"],
    tabs: [
      { href: "/create", label: "Start something new" },
      { href: "/concepts", label: "Concept boards" },
      { href: "/generate", label: "Runs and all controls", counters: ["areas"] },
    ],
    counters: ["areas"],
  },
  {
    key: "projects",
    href: "/projects",
    label: "Projects",
    hint: "Your projects and collections",
    paths: ["/projects"],
    tabs: [
      { href: "/projects", label: "All projects", counters: ["projects"] },
      { href: "/projects?kind=collection", label: "Collections", counters: ["collections"] },
    ],
    counters: ["projects", "collections"],
  },
  {
    key: "brand-studio",
    href: "/brand-studio",
    label: "Brands",
    hint: "Brand Studio: identity, logos, artwork, collections and products for each brand",
    paths: ["/brand-studio"],
  },
  {
    key: "library",
    href: "/library",
    label: "Library",
    hint: "Everything made so far",
    paths: ["/library", "/artwork", "/studio", "/showcase", "/ideas", "/review", "/brands", "/universes", "/topics", "/themes", "/graph", "/benchmark", "/knowledge", "/styles"],
    tabs: [
      { href: "/library", label: "Overview" },
      { href: "/artwork", label: "Artwork", counters: ["artwork", "artwork_versions"] },
      { href: "/studio", label: "Artwork being edited", counters: ["studio"] },
      { href: "/showcase", label: "Front + Back showcases" },
      { href: "/ideas", label: "Ideas", counters: ["ideas"] },
      { href: "/review", label: "Ideas to review", counters: ["review"] },
      { href: "/brands", label: "Brands", counters: ["brands"] },
      { href: "/universes", label: "Universes", counters: ["universes"] },
      { href: "/topics", label: "Art topics", counters: ["topics"] },
      { href: "/themes", label: "Categories", counters: ["themes"] },
      { href: "/graph", label: "Idea map" },
      { href: "/benchmark", label: "Design benchmark" },
      { href: "/knowledge", label: "Art knowledge" },
      { href: "/styles", label: "Visual styles" },
      { href: "/dna", label: "Artwork DNA" },
    ],
    counters: ["artwork", "artwork_versions", "studio", "ideas", "review", "brands", "universes", "topics", "themes"],
  },
  {
    key: "notifications",
    href: "/notifications",
    label: "Notifications",
    hint: "What changed",
    paths: ["/notifications"],
  },
];

export const SETTINGS: NavSection = {
  key: "settings",
  href: "/settings",
  label: "Settings",
  hint: "How the factory runs",
  paths: ["/settings", "/control", "/execution", "/budgets", "/logs", "/equipment", "/exclusions"],
  tabs: [
    { href: "/settings", label: "General" },
    { href: "/control", label: "Factory controls and scheduler" },
    { href: "/execution", label: "AI providers", counters: ["execution"] },
    { href: "/budgets", label: "Budgets", counters: ["budgets"] },
    { href: "/equipment", label: "Equipment", counters: ["equipment"] },
    { href: "/exclusions", label: "Exclusions", counters: ["exclusions"] },
    { href: "/logs", label: "Activity log" },
  ],
  counters: ["execution", "budgets", "equipment", "exclusions"],
};

/** Counters that report problems (shown red) rather than new things. */
export const ALERT_COUNTERS = new Set(["execution", "budgets"]);

export function sectionOf(path: string): NavSection | null {
  if (path === "/" || path === "") return SECTIONS[0] ?? null;
  for (const s of [...SECTIONS, SETTINGS]) {
    if (s.paths.some((p) => path === p || path.startsWith(`${p}/`))) return s;
  }
  return null;
}

/** Whether a tab is the one showing (tabs may carry a ?kind= query). */
export function tabActive(tab: NavTab, path: string, kind: string | null): boolean {
  const [base = "", query = ""] = tab.href.split("?");
  if (!(path === base || path.startsWith(`${base}/`))) return false;
  const want = new URLSearchParams(query).get("kind");
  return want ? kind === want : !(base === "/projects" && kind === "collection");
}

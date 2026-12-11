import type { components } from "./schema";

export type S = components["schemas"];
export type Status = S["Status"];
export type IdeaSummary = S["IdeaSummary"];
export type IdeaPage = S["IdeaPage"];
export type IdeaDetail = S["IdeaDetail"];
export type ReviewQueue = S["ReviewQueue"];
export type ReviewItem = S["ReviewItem"];
export type Themes = S["Themes"];
export type AssetSummary = S["AssetSummary"];
export type AssetDetail = S["AssetDetail"];
export type Execution = S["Execution"];
export type Budgets = S["Budgets"];
export type Settings = S["Settings"];
export type Similarity = S["Similarity"];
export type AuditEntry = S["AuditEntry"];
export type Metrics = S["Metrics"];
export type Job = S["Job"];
export type Activity = S["Activity"];
export type ArtworkSummary = S["ArtworkSummary"];
export type ArtworkPage = S["ArtworkPage"];
export type ArtworkDetail = S["ArtworkDetail"];
export type ArtworkFacets = S["ArtworkFacets"];
export type ArtworkVersion = S["ArtworkVersion"];
export type ArtTopic = S["ArtTopic"];
export type ArtTopicList = S["ArtTopicList"];
export type AuthStatus = S["AuthStatus"];
export type IdeaGraph = S["IdeaGraph"];
export type GraphNode = S["GraphNode"];

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

/** Fired when the app answers 401: the session ended, so the sign-in screen shows. */
export const SIGNED_OUT_EVENT = "factory:signed-out";

async function handle<T>(res: Response): Promise<T> {
  if (res.status === 401 && typeof window !== "undefined") window.dispatchEvent(new Event(SIGNED_OUT_EVENT));
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail))
        detail = body.detail
          .map((d: { msg?: string; loc?: unknown[] }) =>
            [d.loc?.slice(1).join("."), d.msg].filter(Boolean).join(": "),
          )
          .join("; ");
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

export async function get<T>(path: string, params?: Record<string, string | number | undefined>): Promise<T> {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params ?? {})) if (v !== undefined && v !== "") qs.set(k, String(v));
  const url = `/api${path}${qs.size ? `?${qs}` : ""}`;
  return handle<T>(await fetch(url, { cache: "no-store" }));
}

export async function send<T>(method: "POST" | "PUT", path: string, body: unknown): Promise<T> {
  return handle<T>(
    await fetch(`/api${path}`, {
      method,
      headers: { "Content-Type": "application/json", "X-Factory-Client": "command-center" },
      body: JSON.stringify(body),
    }),
  );
}

export const assetUrl = (id: string) => `/api/assets/${id}/file`;
export type JobRequest = S["JobRequest"];
export type BrandSummary = S["BrandSummary"];
export type BrandDetail = S["BrandDetail"];
export type UniverseSummary = S["UniverseSummary"];
export type UniverseDetail = S["UniverseDetail"];
export type CreativeMode = S["CreativeMode"];
export type ProductSpec = S["ProductSpecOut"];

// Creative Projects and the Generation Control Center (ADR 0020).
export type ProjectSummary = S["ProjectSummary"];
export type ProjectDetail = S["ProjectDetail"];
export type ProjectMember = S["Member"];
export type CreativeProfile = S["Profile"];
export type RuleView = S["RuleView"];
export type RunSummary = S["RunSummary"];
export type SchedulerState = S["SchedulerState"];
export type RunDetail = S["RunDetail"];
export type StartedRun = S["StartedRun"];
export type Proposal = S["Proposal"];
export type AreaView = S["AreaView"];
export type TaxonomyView = S["TaxonomyView"];
export type Preset = S["Preset"];
export type Preview = S["Preview"];
export type Suggestion = S["Suggestion"];
export type Quarantined = S["Quarantined"];
export type Capabilities = S["Capabilities"];
export type DevelopmentPaths = S["DevelopmentPaths"];
export type BrandDevelopment = S["BrandDevelopment"];
export type SubjectProfile = S["SubjectProfile"];
export type AreaPick = S["AreaPick"];
export type KeywordPick = S["KeywordPick"];
/** A run configuration as sent: every field is optional, the server fills in defaults. */
export type GenConfig = Partial<S["GenerationConfig"]>;
export type OutputType = NonNullable<GenConfig["output_types"]>[number];
export type ItemRef = { kind: "artwork" | "idea"; id: string };
export type Recent = S["Recent"];
export type RecentItem = S["RecentItem"];
export type ProjectLayout = S["ProjectLayout"];

"use client";

import { get } from "@/lib/api";
import { useData } from "@/lib/hooks";
import { Badge, Card } from "@/components/ui";

type Finding = { kind: string; level: string; message: string };
type Use = { name: string; role?: string; requirement?: string; owned?: boolean };
type Step = { order?: number; process?: string; equipment?: string; materials?: string[] };
type Plan = {
  id: string;
  version: number;
  status: string;
  plan: { sequence?: Step[] } & Record<string, unknown>;
  checks: { findings?: Finding[]; uses?: Use[] } & Record<string, unknown>;
  authorized_by: string | null;
};

const STATUS: Record<string, { label: string; tone: "ok" | "warn" | "bad" | "plain" }> = {
  compatible_verified: { label: "Compatible (verified)", tone: "ok" },
  compatible_unverified: { label: "Compatible, not verified", tone: "warn" },
  unknown: { label: "Unknowns to check", tone: "warn" },
  outside_selection: { label: "Outside the selected equipment", tone: "bad" },
  incompatible: { label: "Incompatible", tone: "bad" },
  unsafe: { label: "Unsafe", tone: "bad" },
};

/** The checked manufacturing plan of an idea: the machines it needs, the steps and what the
 *  factory's deterministic check found. */
export function IdeaPlans({ ideaId }: { ideaId: string }) {
  const res = useData(() => get<{ plans: Plan[]; note: string }>(`/equipment/plans/${ideaId}`), [ideaId]);
  const plan = res.data?.plans[0];
  if (!plan) return null;
  const st = STATUS[plan.status] ?? { label: plan.status, tone: "plain" as const };
  const findings = (plan.checks.findings ?? []).filter((f) => f.level !== "ok");
  return (
    <Card title="Manufacturing plan">
      <div className="space-y-3 text-sm" data-testid="idea-plan">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={st.tone}>{st.label}</Badge>
          <span className="text-xs text-mute">version {plan.version}</span>
          {plan.authorized_by && <Badge tone="ok">authorized by {plan.authorized_by}</Badge>}
        </div>
        {(plan.checks.uses ?? []).length > 0 && (
          <div>
            <div className="text-xs uppercase tracking-wider text-gold/80">Equipment</div>
            <ul className="mt-1 space-y-1">
              {(plan.checks.uses ?? []).map((u, i) => (
                <li key={i}>
                  {u.name} <span className="text-xs text-mute">({[u.role, u.requirement, u.owned === true ? "held" : u.owned === false ? "not held yet" : ""].filter(Boolean).join(", ")})</span>
                </li>
              ))}
            </ul>
          </div>
        )}
        {(plan.plan.sequence ?? []).length > 0 && (
          <div>
            <div className="text-xs uppercase tracking-wider text-gold/80">Steps</div>
            <ol className="mt-1 list-decimal space-y-1 pl-5">
              {(plan.plan.sequence ?? []).map((s, i) => (
                <li key={i}>
                  {String(s.process ?? "").replaceAll("_", " ")}
                  {s.equipment ? ` on ${s.equipment}` : ""}
                  {s.materials?.length ? <span className="text-xs text-mute"> · {s.materials.join(", ")}</span> : null}
                </li>
              ))}
            </ol>
          </div>
        )}
        {findings.length > 0 && (
          <div>
            <div className="text-xs uppercase tracking-wider text-gold/80">What the check found</div>
            <ul className="mt-1 space-y-1">
              {findings.slice(0, 12).map((f, i) => (
                <li key={i} className="text-xs">
                  <Badge tone={f.level === "unsafe" || f.level === "incompatible" || f.level === "outside_selection" ? "bad" : "warn"}>{f.level.replaceAll("_", " ")}</Badge>{" "}
                  {f.message}
                </li>
              ))}
            </ul>
          </div>
        )}
        <p className="text-xs text-mute">{res.data?.note}</p>
      </div>
    </Card>
  );
}

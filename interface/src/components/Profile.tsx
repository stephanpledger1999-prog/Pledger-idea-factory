"use client";

import { useState } from "react";
import { send, type CreativeProfile } from "@/lib/api";
import { useAction, useOperator } from "@/lib/hooks";
import { JobForm } from "@/components/Jobs";
import { Badge, Button, Card, ErrorBox, input, when } from "@/components/ui";

const LIST_FIELDS = ["subject_matter", "styles", "color_palette", "recurring_symbols", "themes", "characters", "commercial_applications", "gaps", "related_directions", "reference_conflicts"] as const;
const TEXT_FIELDS = ["summary", "composition", "emotional_tone", "visual_identity", "typography", "design_language", "creative_philosophy", "target_audience", "relationships", "feedback_summary"] as const;
const label = (k: string) => k.replaceAll("_", " ");

/**
 * The creative (concept) profile of a project, artwork, idea or brand: what it is about, how
 * it looks, its tone and where it could go. Built by an analysis job that looks at the
 * images when it can (marked "from the images" or "text only"); a person's edit is saved as
 * a new version, so earlier versions are kept.
 */
export function ProfileCard({
  kind,
  id,
  profile,
  versions,
  memberIds = [],
  onChanged,
}: {
  kind: "project" | "artwork" | "idea" | "brand";
  id: string;
  profile: CreativeProfile | null | undefined;
  versions: number;
  memberIds?: string[];
  onChanged: () => void;
}) {
  const { operator } = useOperator();
  const act = useAction();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<Record<string, unknown>>({});
  const [textOnly, setTextOnly] = useState(false);
  const p = (profile?.profile ?? {}) as Record<string, unknown>;
  const save = () =>
    act.run(async () => {
      // List fields are edited one item per line and only split when saved, so items may
      // contain commas ("bold, geometric") and survive an edit-and-save round trip.
      const profileOut: Record<string, unknown> = { ...draft };
      for (const k of LIST_FIELDS) {
        const v = draft[k];
        if (typeof v === "string") profileOut[k] = v.split("\n").map((s) => s.trim()).filter(Boolean);
      }
      const body = { actor: operator, profile: profileOut };
      await send("PUT", kind === "project" ? `/projects/${id}/profile` : `/profiles/${kind}/${id}`, body);
      setEditing(false);
      onChanged();
    });
  return (
    <Card
      title={kind === "project" ? "Creative profile" : "Concept profile"}
      right={profile && <span className="text-[11px] text-mute">v{profile.version} of {versions}</span>}
    >
      <ErrorBox error={act.error} />
      {profile ? (
        <div className="space-y-1.5 text-xs" data-testid="profile">
          <div className="flex flex-wrap gap-1">
            <Badge tone={profile.visual ? "ok" : "warn"}>{profile.visual ? "from the images" : "text only"}</Badge>
            <Badge>{profile.source === "edited" ? `edited by ${profile.created_by}` : "analysis"}</Badge>
            <span className="text-mute">{when(profile.created_at)}</span>
          </div>
          {!editing ? (
            <>
              <p className="text-sm text-text">{String(p.summary ?? "")}</p>
              {LIST_FIELDS.map((k) =>
                Array.isArray(p[k]) && (p[k] as unknown[]).length ? (
                  <div key={k}>
                    <span className="text-mute">{label(k)}: </span>
                    {(p[k] as unknown[]).map(String).join(" · ")}
                  </div>
                ) : null,
              )}
              {TEXT_FIELDS.filter((k) => k !== "summary").map((k) =>
                p[k] ? (
                  <div key={k}>
                    <span className="text-mute">{label(k)}: </span>
                    {String(p[k])}
                  </div>
                ) : null,
              )}
              <Button
                small
                disabled={!operator}
                onClick={() => {
                  const next: Record<string, unknown> = { ...p };
                  for (const k of LIST_FIELDS) next[k] = Array.isArray(p[k]) ? (p[k] as unknown[]).map(String).join("\n") : "";
                  setDraft(next);
                  setEditing(true);
                }}
              >
                Edit profile
              </Button>
            </>
          ) : (
            <div className="space-y-1">
              {TEXT_FIELDS.map((k) => (
                <label key={k} className="block text-mute">
                  {label(k)}
                  <textarea value={String(draft[k] ?? "")} onChange={(e) => setDraft({ ...draft, [k]: e.target.value })} rows={k === "summary" ? 3 : 1} className={`${input} mt-0.5 w-full`} />
                </label>
              ))}
              {LIST_FIELDS.map((k) => (
                <label key={k} className="block text-mute">
                  {label(k)} (one per line)
                  <textarea
                    value={String(draft[k] ?? "")}
                    onChange={(e) => setDraft({ ...draft, [k]: e.target.value })}
                    rows={Math.min(6, Math.max(2, String(draft[k] ?? "").split("\n").length))}
                    className={`${input} mt-0.5 w-full`}
                  />
                </label>
              ))}
              <div className="flex gap-2">
                <Button small tone="gold" disabled={act.busy} onClick={() => void save()}>
                  Save as new version
                </Button>
                <Button small tone="ghost" onClick={() => setEditing(false)}>
                  Cancel
                </Button>
              </div>
            </div>
          )}
        </div>
      ) : (
        <p className="text-xs text-mute">No profile yet. Analyze to build one: subject matter, styles, composition, palette, tone, symbols, themes, audience, commercial uses and gaps.</p>
      )}
      <div className="mt-3 border-t border-line/50 pt-2">
        <JobForm
          submitLabel={profile ? "Analyze again" : "Analyze"}
          body={() => ({ kind: "analyze", subject_kind: kind, subject_id: id, member_ids: kind === "project" ? memberIds : [], text_only: textOnly })}
          onFinished={() => onChanged()}
          note={memberIds.length && kind === "project" ? `Only the ${memberIds.length} selected item(s).` : "Looks at up to 6 images with Codex, then writes the profile with Claude."}
        >
          <label className="flex items-center gap-1 text-xs text-mute">
            <input type="checkbox" checked={textOnly} onChange={(e) => setTextOnly(e.target.checked)} /> text only (don&apos;t look at the images)
          </label>
        </JobForm>
      </div>
    </Card>
  );
}

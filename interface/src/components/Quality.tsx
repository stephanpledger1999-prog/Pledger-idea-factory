"use client";

import Link from "next/link";
import { get, send, type S } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Card, ErrorBox, cx, when } from "@/components/ui";
import { JobForm } from "@/components/Jobs";
import { CritiqueView, WhyItWorks, isCritiqueV2, type CritiqueV2 } from "@/components/Critique";

type QualityView = S["QualityView"];
type Edit = { target: string; instruction: string; scope: string; priority: number };
type Defect = { kind: string; where?: string; severity: string };
type Review = {
  scores?: Record<string, number | null>;
  explanations?: Record<string, string>;
  text_found?: string;
  spelling_ok?: boolean | null;
  defects?: Defect[];
  suggested_edits?: Edit[];
  summary?: string;
};
type Size = { application: string; printed_in: number[]; dpi: number; status: string };
type Proc = { process: string; ok: boolean; notes: string[] };
type Technical = {
  width?: number;
  height?: number;
  has_alpha?: boolean;
  significant_colors?: number;
  tonal_contrast?: number;
  print_sizes?: Size[];
  processes?: Proc[];
  issues?: string[];
  ready?: boolean;
};

const SCOPE: Record<string, string> = {
  region: "one area",
  whole: "whole image",
  typography: "lettering",
  color: "colours",
};

function tone(v: number | null | undefined) {
  if (v == null) return "text-mute";
  return v >= 7.5 ? "text-ok" : v >= 5.5 ? "text-text" : "text-warn";
}

/** The art director's review of the image, kept apart from production readiness. */
export function QualityPanel({ artworkId, onChanged }: { artworkId: string; onChanged?: () => void }) {
  const q = useData(() => get<QualityView>(`/artwork/${artworkId}/quality`), [artworkId]);
  const v = q.data;
  if (!v) return null;
  const vq = v.visual_quality as { scores: Review; overall: number | null; evaluator: string; created_at: string } | null;
  const review = vq?.scores ?? null;
  const v2 = isCritiqueV2(vq?.evaluator);
  const tech = (v.technical as { scores: Technical; created_at: string } | null)?.scores ?? null;
  const concept = v.concept as Record<string, string | number | null> | null;
  const revisions = v.revisions as {
    id: string;
    title: string;
    overall: number | null;
    edit?: { instruction?: string; fix?: { target: string; instruction: string }; scope?: string; region?: { checks?: { outside_unchanged?: boolean } } } | null;
  }[];
  const parent = v.parent as { id: string; relation: string } | null;
  const edits = [...(review?.suggested_edits ?? [])].sort((a, b) => a.priority - b.priority);

  return (
    <div className="mt-4 space-y-3" data-testid="quality-panel">
      <div className="text-[11px] uppercase tracking-[0.14em] text-mute">Design quality</div>

      {concept && (
        <div className="rounded-md border border-line p-2 text-xs">
          <div className="text-text">
            Idea: <span className="text-gold">{String(concept.title ?? "")}</span>
          </div>
          <div className="mt-0.5 text-mute">
            {String(concept.strategy_label ?? "")}
            {concept.angle ? ` · ${String(concept.angle)}` : ""}
            {concept.quality_mode ? ` · made in ${String(concept.quality_mode)}` : ""}
          </div>
          {concept.core_idea && <p className="mt-1">{String(concept.core_idea)}</p>}
          {concept.message && <p className="mt-1 text-mute">Message: {String(concept.message)}</p>}
          {concept.slogan && <p className="mt-1 text-mute">Lettering: “{String(concept.slogan)}”</p>}
        </div>
      )}

      <WhyItWorks artworkId={artworkId} />

      {review && v2 ? (
        <CritiqueView review={review as CritiqueV2} evaluator={vq!.evaluator} createdAt={vq!.created_at} labels={v.critique_labels} artworkId={artworkId} />
      ) : review ? (
        <div className="rounded-md border border-line p-2 text-xs">
          <div className="flex items-baseline justify-between">
            <span className="text-text">Art director&apos;s review</span>
            <span className={cx("text-base font-semibold", tone(vq?.overall))}>{vq?.overall?.toFixed(1) ?? "–"}/10</span>
          </div>
          {review.summary && <p className="mt-1">{review.summary}</p>}
          <div className="mt-2 grid grid-cols-1 gap-x-3 gap-y-0.5 sm:grid-cols-2">
            {Object.entries(v.criteria).map(([k, label]) => {
              const s = review.scores?.[k];
              if (s == null) return null;
              return (
                <div key={k} className="flex justify-between" title={review.explanations?.[k] ?? ""}>
                  <span className="text-mute">{label}</span>
                  <span className={tone(s)}>{s}</span>
                </div>
              );
            })}
          </div>
          {review.spelling_ok === false && (
            <p className="mt-2 text-warn">Lettering is misspelled{review.text_found ? `: it reads “${review.text_found}”` : ""}.</p>
          )}
          {(review.defects?.length ?? 0) > 0 && (
            <ul className="mt-2 list-disc pl-4 text-mute">
              {review.defects!.map((d, i) => (
                <li key={i} className={d.severity === "minor" ? "" : "text-warn"}>
                  {d.kind}
                  {d.where ? ` (${d.where})` : ""} · {d.severity}
                </li>
              ))}
            </ul>
          )}
          {edits.length > 0 && (
            <div className="mt-2">
              <div className="text-text">Suggested edits</div>
              <ol className="mt-1 list-decimal space-y-1 pl-4">
                {edits.map((e, i) => (
                  <li key={i}>
                    <span className="text-mute">{SCOPE[e.scope] ?? e.scope}: </span>
                    {e.target}. {e.instruction}
                  </li>
                ))}
              </ol>
              <Link
                href={`/studio?artwork=${artworkId}&step=edit`}
                className="mt-2 inline-block rounded-md border border-line bg-coal px-3 py-1 hover:border-gold/60"
                title="Open the Studio to make one of these edits; the original stays as it is"
              >
                Make an edit in the Studio
              </Link>
            </div>
          )}
          <p className="mt-2 text-mute">Reviewed {when(vq!.created_at)}. Scores are a model&apos;s judgment of the image, not a sales forecast.</p>
        </div>
      ) : (
        <p className="text-xs text-mute">No art director review yet.</p>
      )}

      {tech && (
        <div className="rounded-md border border-line p-2 text-xs">
          <div className="flex items-baseline justify-between">
            <span className="text-text">Production checks (measured, not judged)</span>
            <span className={tech.ready ? "text-ok" : "text-warn"}>{tech.ready ? "no problems found" : `${tech.issues?.length ?? 0} to fix`}</span>
          </div>
          <p className="mt-1 text-mute">
            {tech.width}×{tech.height} px · {tech.has_alpha ? "transparent background" : "no transparency"} · {tech.significant_colors} main colours · contrast {tech.tonal_contrast}
          </p>
          {(tech.print_sizes ?? []).map((s) => (
            <div key={s.application} className={cx(s.status === "too_low" ? "text-warn" : s.status === "good" ? "text-ok" : "text-text")}>
              {s.application}: {s.dpi} dpi at {s.printed_in[0]}×{s.printed_in[1]} in
            </div>
          ))}
          {(tech.processes ?? []).map((p) => (
            <div key={p.process} className={p.ok ? "text-mute" : "text-warn"}>
              {p.process}: {p.ok ? "fine" : p.notes.join("; ")}
            </div>
          ))}
          {(tech.issues?.length ?? 0) > 0 && (
            <ul className="mt-1 list-disc pl-4 text-warn">
              {tech.issues!.map((s, i) => (
                <li key={i}>{s}</li>
              ))}
            </ul>
          )}
        </div>
      )}
      <p className="text-[11px] text-mute">{v.note}</p>

      {(revisions.length > 0 || parent) && (
        <div className="text-xs">
          {parent && (
            <p className="text-mute">
              This is a {parent.relation} of{" "}
              <Link className="text-gold hover:underline" href={`/artwork?id=${parent.id}`}>
                the earlier piece
              </Link>
              ; the earlier piece is kept.
            </p>
          )}
          {revisions.map((r) => (
            <div key={r.id}>
              <Link className="text-gold hover:underline" href={`/artwork?id=${r.id}`}>
                Revision: {r.title}
              </Link>{" "}
              <span className={tone(r.overall)}>{r.overall != null ? `${r.overall.toFixed(1)}/10` : ""}</span>
              {r.edit?.instruction && <span className="text-mute"> · {r.edit.instruction}</span>}
              {r.edit?.fix && (
                <span className="text-mute">
                  {" "}
                  · fixed {r.edit.scope === "region" ? "one area" : (r.edit.scope ?? "")}: {r.edit.fix.target}
                  {r.edit.region?.checks?.outside_unchanged ? " (everything outside it unchanged)" : ""}
                </span>
              )}
            </div>
          ))}
        </div>
      )}

      <TasteButtons artworkId={artworkId} />

      <details className="rounded-md border border-line p-2">
        <summary className="cursor-pointer text-xs text-gold">{review ? "Critique again" : "Ask for a critique"}</summary>
        <div className="mt-2">
          <JobForm
            submitLabel="Review this artwork"
            body={() => ({ kind: "review_art", artwork_id: artworkId })}
            onFinished={() => {
              void q.reload();
              onChanged?.();
            }}
            note="One look at the image by the art critic (set in Settings). It suggests edits; it never changes the artwork."
          />
        </div>
      </details>
    </div>
  );
}

type ArtworkTaste = S["ArtworkTaste"];
type TasteProfile = S["TasteProfile"];

/** Creative DNA: like or dislike one aspect of a piece (personal taste, not demand). */
export function TasteButtons({ artworkId }: { artworkId: string }) {
  const { operator } = useOperator();
  const t = useData(() => (operator ? get<ArtworkTaste>(`/artwork/${artworkId}/taste`, { actor: operator }) : Promise.resolve(null)), [artworkId, operator]);
  const act = useAction();
  if (!operator || !t.data) return null;
  const marks = new Map(t.data.marks.map((m) => [m.aspect, m.verdict]));
  const mark = (aspect: string, verdict: "like" | "dislike") =>
    act.run(async () => {
      const next = marks.get(aspect) === verdict ? "clear" : verdict;
      t.setData(await send<ArtworkTaste>("POST", `/artwork/${artworkId}/taste`, { actor: operator, aspect, verdict: next }));
    });
  return (
    <div className="rounded-md border border-line p-2 text-xs" data-testid="taste-buttons">
      <div className="text-text">What do you like about it?</div>
      <p className="text-mute">Teaches your Creative DNA. It is your taste, not a sales signal, and a third of new ideas still explore freely.</p>
      <ErrorBox error={act.error} />
      <div className="mt-1 grid grid-cols-1 gap-1 sm:grid-cols-2">
        {Object.entries(t.data.aspects).map(([aspect, label]) => {
          const v = marks.get(aspect);
          return (
            <div key={aspect} className="flex items-center justify-between gap-2">
              <span className="text-mute">{label}</span>
              <span className="flex gap-1">
                <button
                  type="button"
                  disabled={act.busy}
                  aria-pressed={v === "like"}
                  aria-label={`Like the ${label.toLowerCase()}`}
                  onClick={() => void mark(aspect, "like")}
                  className={cx("rounded border px-1.5", v === "like" ? "border-ok text-ok" : "border-line text-mute hover:border-gold/60")}
                >
                  +
                </button>
                <button
                  type="button"
                  disabled={act.busy}
                  aria-pressed={v === "dislike"}
                  aria-label={`Dislike the ${label.toLowerCase()}`}
                  onClick={() => void mark(aspect, "dislike")}
                  className={cx("rounded border px-1.5", v === "dislike" ? "border-warn text-warn" : "border-line text-mute hover:border-gold/60")}
                >
                  −
                </button>
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

/** Settings: what the factory has learned about the signed-in person's taste. */
export function CreativeDnaCard() {
  const { operator } = useOperator();
  const p = useData(() => (operator ? get<TasteProfile>("/creative/taste", { actor: operator }) : Promise.resolve(null)), [operator]);
  if (!operator) return null;
  const d = p.data;
  return (
    <Card title="Your Creative DNA">
      {!d ? (
        <p className="text-xs text-mute">Loading…</p>
      ) : (
        <div className="space-y-2 text-xs">
          <p className="text-mute">{d.note}</p>
          {!d.enough ? (
            <p className="text-mute">
              Not enough feedback yet ({d.signals} so far, 3 needed). Use the + and − buttons under &quot;What do you like about it?&quot; on any artwork, or rate pieces with stars.
            </p>
          ) : (
            <div className="grid gap-1 sm:grid-cols-2">
              {Object.entries(d.aspects).map(([aspect, v]) => (
                <div key={aspect}>
                  <span className="text-text">{d.labels[aspect] ?? aspect}</span>
                  {(v.like?.length ?? 0) > 0 && <div className="text-ok">likes {v.like!.map((x) => String(x[0])).join("; ")}</div>}
                  {(v.dislike?.length ?? 0) > 0 && <div className="text-warn">dislikes {v.dislike!.map((x) => String(x[0])).join("; ")}</div>}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </Card>
  );
}

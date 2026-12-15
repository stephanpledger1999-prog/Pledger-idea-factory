"use client";

import Link from "next/link";
import { useState } from "react";
import { get, send, type S } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Card, ErrorBox, Loading, cx, input, when } from "@/components/ui";
import { METHODS } from "@/lib/artDirection";

type Box = { x0: number; y0: number; x1: number; y1: number };
type Finding = { dimension: string; observation: string; assessment: string; why?: string; knowledge?: string[]; improvement?: string };
type Fix = { target: string; instruction: string; scope: string; dimension: string; priority: number; box?: Box | null };
export type CritiqueV2 = {
  seen?: string;
  findings?: Finding[];
  preserve?: string[];
  intentional_breaks?: { rule: string; effect: string }[];
  ai_habits?: string[];
  text_found?: string;
  spelling_ok?: boolean | null;
  defects?: { kind: string; where?: string; severity: string }[];
  fixes?: Fix[];
  summary?: string;
  fix_check?: { resolved: boolean; regressions: string[]; note: string } | null;
  /** ADR 0033: the picture compared with the person's art direction settings. */
  direction_check?: { matches: boolean; too_literal: boolean; avoided_seen: string[]; off_settings: string[]; note: string } | null;
  critic?: string;
  /** ADR 0038: the 100-point rubric, judged from the image alone, and the art director's verdict. */
  rubric?: Record<string, number> | null;
  score?: number | null;
  desirability?: Record<string, number> | null;
  verdict?: string | null;
  redirect?: string;
  mundane_subject?: boolean | null;
  art_director?: { verdict: string; reasons?: string[]; critic_verdict?: string | null; score?: number | null; target: number; ambition?: string; action?: string } | null;
};

const RUBRIC: [string, string, number][] = [
  ["visual_impact", "Visual impact", 20],
  ["originality", "Originality", 15],
  ["artistic_execution", "Artistic execution", 15],
  ["emotional_impact", "Emotional impact", 15],
  ["composition", "Composition", 10],
  ["visual_storytelling", "Visual storytelling", 10],
  ["audience_brand", "Audience & brand", 10],
  ["commercial_desirability", "Commercial desirability", 5],
];
const VERDICT: Record<string, { label: string; cls: string }> = {
  approve: { label: "Approve", cls: "text-ok" },
  minor_refinement: { label: "Minor refinement", cls: "text-gold" },
  major_revision: { label: "Major revision", cls: "text-warn" },
  replace_composition: { label: "Replace composition", cls: "text-warn" },
  replace_subject: { label: "Replace subject", cls: "text-warn" },
  abandon: { label: "Abandon and start again", cls: "text-warn" },
};

/** The rubric score and the art director's verdict, when the critique has them. */
function RubricView({ review }: { review: CritiqueV2 }) {
  const ad = review.art_director;
  if (review.score == null || !review.rubric) return null;
  const v = VERDICT[ad?.verdict ?? review.verdict ?? ""];
  return (
    <div className="mt-1 rounded border border-line p-1.5" data-testid="critique-rubric">
      <div className="flex items-baseline justify-between">
        <span>
          <span className={cx("text-sm font-semibold", ad && review.score >= ad.target ? "text-ok" : "text-warn")}>{review.score}</span>
          <span className="text-mute">/100{ad ? ` · target ${ad.target}` : ""}</span>
        </span>
        {v && <span className={v.cls} data-testid="critique-verdict">Art director: {v.label}</span>}
      </div>
      <div className="mt-1 grid grid-cols-2 gap-x-3 gap-y-0.5 sm:grid-cols-4">
        {RUBRIC.map(([k, label, max]) => (
          <span key={k} className="text-mute">
            {label} <span className="text-text">{review.rubric?.[k] ?? "?"}</span>/{max}
          </span>
        ))}
      </div>
      {ad?.reasons?.length ? <p className="mt-0.5 text-mute">Why: {ad.reasons.join("; ")}</p> : null}
      {review.redirect && <p className="mt-0.5 text-mute">Next: {review.redirect}</p>}
      <p className="mt-0.5 text-[10px] text-mute">Scored from the image alone; the concept&apos;s explanation is not shown to the critic.</p>
    </div>
  );
}

const SETTING_LABEL: Record<string, string> = {
  interpretation: "interpretation",
  maturity: "art maturity",
  intensity: "visual intensity",
  detail: "detail",
  gym_imagery: "gym imagery",
  anime_influence: "anime influence",
  garment: "garment layout",
};

const ASSESS: Record<string, { label: string; cls: string }> = {
  strong: { label: "strong", cls: "text-ok" },
  works: { label: "works", cls: "text-text" },
  mixed: { label: "mixed", cls: "text-gold" },
  weak: { label: "weak", cls: "text-warn" },
  not_applicable: { label: "n/a", cls: "text-mute" },
};
const SCOPE: Record<string, string> = { region: "one area", whole: "whole image", typography: "lettering", color: "colours" };
const CRITIC: Record<string, string> = { codex_cli: "Codex", claude_cli: "Claude" };

export const isCritiqueV2 = (evaluator: string | null | undefined) => /^critique-v[23]/.test(evaluator ?? "");

function KeyChips({ keys, names }: { keys?: string[]; names?: Record<string, { name: string }> }) {
  if (!keys?.length) return null;
  return (
    <span className="ml-1">
      {keys.map((k) => (
        <Link key={k} href={`/knowledge?key=${k}`} className="mr-1 rounded border border-line px-1 text-[10px] text-mute hover:border-gold/60 hover:text-gold">
          {names?.[k]?.name ?? k.replaceAll("_", " ")}
        </Link>
      ))}
    </span>
  );
}

/** The observation-based critique (ADR 0032): what the critic saw, in words, per dimension.
 * No overall score: a number would pretend to measure art objectively. */
export function CritiqueView({
  review,
  evaluator,
  createdAt,
  labels,
  artworkId,
  names,
}: {
  review: CritiqueV2;
  evaluator: string;
  createdAt: string;
  labels: Record<string, string>;
  artworkId: string;
  names?: Record<string, { name: string }>;
}) {
  const [open, setOpen] = useState(false);
  const critic = evaluator.split("@")[1] ?? review.critic ?? "";
  const findings = review.findings ?? [];
  const notable = findings.filter((f) => f.assessment === "strong" || f.assessment === "weak" || f.assessment === "mixed");
  const shown = open ? findings : notable;
  const fixes = [...(review.fixes ?? [])].sort((a, b) => a.priority - b.priority);
  return (
    <div className="rounded-md border border-line p-2 text-xs" data-testid="critique-v2">
      <div className="flex items-baseline justify-between">
        <span className="text-text">Critique of the finished image</span>
        <span className="text-mute">by {CRITIC[critic] ?? critic}{review.score == null ? " · no score" : ""}</span>
      </div>
      <RubricView review={review} />
      {review.summary && <p className="mt-1">{review.summary}</p>}
      {review.seen && (
        <p className="mt-1 text-mute">
          <span className="text-text">What it saw: </span>
          {review.seen}
        </p>
      )}
      {review.fix_check && (
        <p className={cx("mt-1", review.fix_check.resolved && !review.fix_check.regressions.length ? "text-ok" : "text-warn")}>
          Fix check: {review.fix_check.resolved ? "the problem is gone" : "the problem is still there"}
          {review.fix_check.regressions.length ? `; got worse: ${review.fix_check.regressions.join("; ")}` : ""}. {review.fix_check.note}
        </p>
      )}
      {review.direction_check && (
        <p className={cx("mt-1", review.direction_check.matches ? "text-ok" : "text-warn")} data-testid="direction-check">
          Against your art direction: {review.direction_check.matches ? "follows it" : "misses it"}
          {review.direction_check.too_literal ? "; too literal" : ""}
          {review.direction_check.off_settings.length ? `; off on ${review.direction_check.off_settings.map((x) => SETTING_LABEL[x] ?? x).join(", ")}` : ""}
          {review.direction_check.avoided_seen.length ? `; shows looks you avoid: ${review.direction_check.avoided_seen.join(", ")}` : ""}. {review.direction_check.note}
        </p>
      )}
      <div className="mt-2 space-y-1">
        {shown.map((f) => {
          const a = ASSESS[f.assessment] ?? { label: f.assessment, cls: "text-text" };
          return (
            <div key={f.dimension}>
              <span className="text-text">{labels[f.dimension] ?? f.dimension}</span> <span className={a.cls}>({a.label})</span>: {f.observation}
              {f.why && <span className="text-mute"> Why: {f.why}</span>}
              <KeyChips keys={f.knowledge} names={names} />
              {f.improvement && <div className="pl-3 text-mute">→ {f.improvement}</div>}
            </div>
          );
        })}
        {findings.length > notable.length && (
          <button type="button" className="text-gold hover:underline" onClick={() => setOpen(!open)}>
            {open ? "Show only what stands out" : `Show all ${findings.length} dimensions`}
          </button>
        )}
      </div>
      {(review.preserve?.length ?? 0) > 0 && (
        <p className="mt-2">
          <span className="text-ok">Keep: </span>
          {review.preserve!.join("; ")}
        </p>
      )}
      {(review.intentional_breaks?.length ?? 0) > 0 && (
        <div className="mt-1">
          <span className="text-ok">Rules broken on purpose, and working: </span>
          {review.intentional_breaks!.map((b, i) => (
            <span key={i}>
              {i ? "; " : ""}
              {b.rule} ({b.effect})
            </span>
          ))}
        </div>
      )}
      {(review.ai_habits?.length ?? 0) > 0 && (
        <p className="mt-1 text-warn">Familiar AI-image habits: {review.ai_habits!.join("; ")}</p>
      )}
      {review.spelling_ok === false && <p className="mt-1 text-warn">Lettering is misspelled{review.text_found ? `: it reads “${review.text_found}”` : ""}.</p>}
      {(review.defects?.length ?? 0) > 0 && (
        <ul className="mt-1 list-disc pl-4 text-mute">
          {review.defects!.map((d, i) => (
            <li key={i} className={d.severity === "minor" ? "" : "text-warn"}>
              {d.kind}
              {d.where ? ` (${d.where})` : ""} · {d.severity}
            </li>
          ))}
        </ul>
      )}
      {fixes.length > 0 && (
        <div className="mt-2">
          <div className="text-text">Targeted fixes it suggests</div>
          <ol className="mt-1 list-decimal space-y-1 pl-4">
            {fixes.map((e, i) => (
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
      <p className="mt-2 text-mute">Critiqued {when(createdAt)}. A description of what the critic saw and why it matters, not a verdict: your judgement decides.</p>
    </div>
  );
}

type Why = S["WhyItWorks"];
type Decision = { aspect: string; choice: string; purpose: string; knowledge?: string[] };
type Study = {
  understanding: { intent?: string; audience?: string; culture?: string; success?: string; open_questions?: { question: string; assumption: string }[] };
  influences: { key: string; why: string }[];
  directions: { name: string; idea: string; keys?: string[] }[];
  pitfalls: { key: string; why: string }[];
};
type ConceptWhy = {
  core_idea?: string;
  message?: string;
  audience?: string;
  direction?: string;
  influences?: string[];
  rule_breaks?: { key: string; why: string }[];
  interpretation?: string;
  bridge?: string;
  revision?: { failed: string[]; notes: string[]; from_title: string; from_idea: string } | null;
};

const CRITERION: Record<string, string> = {
  literalness: "too literal",
  cartoon_traits: "unwanted cartoon traits",
  maturity: "not mature enough",
  preference_fit: "off your settings",
  originality: "not original enough",
  storytelling: "weak storytelling",
  streetwear_credibility: "not credible as streetwear",
  composition: "composition",
  typography_fit: "no room for the words",
  production: "hard to print",
};

/** "Why it works": the reasoning behind a piece, step by step, with the knowledge each step
 * built on and where that knowledge comes from. */
export function WhyItWorks({ artworkId }: { artworkId: string }) {
  const w = useData(() => get<Why>(`/artwork/${artworkId}/why`), [artworkId]);
  const d = w.data;
  if (!d || (!d.study && !d.concept && d.decisions.length === 0)) return null;
  const names = d.knowledge as Record<string, { name: string; kind_label: string; summary: string; why_it_works: string; provenance: string }>;
  const study = d.study as Study | null;
  const concept = d.concept as ConceptWhy | null;
  const decisions = d.decisions as Decision[];
  return (
    <details className="rounded-md border border-line p-2 text-xs" data-testid="why-it-works">
      <summary className="cursor-pointer text-gold">Why it works</summary>
      <div className="mt-2 space-y-2">
        {study && (
          <div>
            <div className="text-text">1. What you wanted</div>
            <p>{study.understanding.intent}</p>
            {study.understanding.audience && <p className="text-mute">For: {study.understanding.audience}</p>}
            {study.understanding.success && <p className="text-mute">Success: {study.understanding.success}</p>}
            {(study.understanding.open_questions ?? []).map((q, i) => (
              <p key={i} className="text-mute">
                Assumed, since it was unclear: {q.assumption} ({q.question})
              </p>
            ))}
            {study.influences.length > 0 && (
              <div className="mt-1">
                <span className="text-mute">Built on: </span>
                {study.influences.map((i, n) => (
                  <span key={i.key}>
                    {n ? "; " : ""}
                    <Link href={`/knowledge?key=${i.key}`} className="text-gold hover:underline">
                      {names[i.key]?.name ?? i.key}
                    </Link>{" "}
                    <span className="text-mute">({i.why})</span>
                  </span>
                ))}
              </div>
            )}
            {study.pitfalls.length > 0 && <p className="text-mute">Clichés it set out to avoid: {study.pitfalls.map((p) => names[p.key]?.name ?? p.key).join("; ")}</p>}
          </div>
        )}
        {concept && (
          <div>
            <div className="text-text">2. The idea</div>
            {concept.direction && <p className="text-mute">Direction: {concept.direction}</p>}
            {concept.interpretation && <p className="text-mute">Interpretation: {METHODS.find((m) => m.key === concept.interpretation)?.label ?? concept.interpretation}</p>}
            {concept.core_idea && <p>{concept.core_idea}</p>}
            {concept.bridge && <p className="text-mute">How it connects to the audience and words: {concept.bridge}</p>}
            {concept.revision && (
              <p className="text-mute" data-testid="concept-revision">
                The art director sent the first version (“{concept.revision.from_title}”) back before any image was made: {concept.revision.failed.map((f) => CRITERION[f] ?? f).join(", ")}
                {concept.revision.notes.filter(Boolean).length ? ` (${concept.revision.notes.filter(Boolean).join("; ")})` : ""}. This is the rewrite.
              </p>
            )}
            {(concept.influences?.length ?? 0) > 0 && (
              <p className="text-mute">
                Principles: <KeyChips keys={concept.influences} names={names} />
              </p>
            )}
            {(concept.rule_breaks ?? []).map((r) => (
              <p key={r.key} className="text-mute">
                Breaks <span className="text-text">{names[r.key]?.name ?? r.key}</span> on purpose: {r.why}
              </p>
            ))}
          </div>
        )}
        {decisions.length > 0 && (
          <div>
            <div className="text-text">3. Art direction: every choice and its reason</div>
            <ul className="mt-1 space-y-1">
              {decisions.map((x, i) => (
                <li key={i}>
                  <span className="text-mute">{x.aspect}: </span>
                  {x.choice}. <span className="text-mute">Because {x.purpose}</span>
                  <KeyChips keys={x.knowledge} names={names} />
                </li>
              ))}
            </ul>
          </div>
        )}
        {Object.keys(names).length > 0 && (
          <div>
            <div className="text-text">Knowledge behind it</div>
            <ul className="mt-1 space-y-1">
              {Object.entries(names).map(([k, e]) => (
                <li key={k}>
                  <Link href={`/knowledge?key=${k}`} className="text-gold hover:underline">
                    {e.name}
                  </Link>{" "}
                  <span className="text-mute">
                    ({e.kind_label}) {e.why_it_works || e.summary}
                  </span>
                  <div className="pl-3 text-[10px] text-mute">{e.provenance}</div>
                </li>
              ))}
            </ul>
          </div>
        )}
        <p className="text-mute">{d.note}</p>
      </div>
    </details>
  );
}

type Pipeline = S["PipelineSettings"];
type VisionRow = { ok?: boolean; at?: string; detail?: string };

/** Settings card: which creative pipeline runs and who looks at the finished art. */
export function PipelineCard() {
  const p = useData(() => get<Pipeline>("/creative/pipeline"));
  const { operator } = useOperator();
  const act = useAction();
  const d = p.data;
  const save = (body: { engine?: string; critic?: string }) =>
    act.run(async () => p.setData(await send<Pipeline>("PUT", "/creative/pipeline", { actor: operator, ...body })));
  const vision = (d?.vision ?? {}) as Record<string, VisionRow>;
  const claude = vision.claude_cli;
  return (
    <Card title="Creative pipeline">
      <ErrorBox error={p.error || act.error} />
      {!d ? (
        <Loading />
      ) : (
        <div className="grid gap-4 text-sm">
          <div>
            <p className="mb-1 text-mute">How new artwork is thought through</p>
            {Object.entries(d.engines).map(([key, label]) => (
              <label key={key} className="flex items-start gap-2 py-0.5">
                <input type="radio" name="engine" checked={d.engine === key} disabled={!operator || act.busy} onChange={() => save({ engine: key })} className="mt-1" />
                <span>
                  <span className="text-text">{key === "v2" ? "Artistic pipeline" : "Earlier creative engine"}</span>
                  <span className="block text-xs text-mute">{label}</span>
                </span>
              </label>
            ))}
          </div>
          <div>
            <p className="mb-1 text-mute">Who critiques the finished image</p>
            {Object.entries(d.critics).map(([key, label]) => {
              const locked = key === "claude_cli" && !claude?.ok;
              return (
                <label key={key} className={cx("flex items-start gap-2 py-0.5", locked && "opacity-60")}>
                  <input type="radio" name="critic" checked={d.critic === key} disabled={!operator || act.busy || locked} onChange={() => save({ critic: key })} className="mt-1" />
                  <span>
                    <span className="text-text">{key === "claude_cli" ? "Claude" : "Codex"}</span>
                    {d.critic === key && d.critic_model && <span className="ml-1 text-xs text-mute">({d.critic_model})</span>}
                    <span className="block text-xs text-mute">{label}</span>
                  </span>
                </label>
              );
            })}
            <p className="mt-2 text-xs text-mute">
              {claude?.ok
                ? `Claude passed the vision check on this computer ${when(claude.at ?? "")}.`
                : claude
                  ? `Claude's last vision check failed ${when(claude.at ?? "")}: ${claude.detail ?? ""}`
                  : "Claude can critique only after it passes a vision check on this computer. Run on the PC: uv run python -m idea_factory.cli vision-check --backend claude_cli"}
            </p>
          </div>
        </div>
      )}
    </Card>
  );
}

export type KnowledgePicks = { pin: string[]; avoid: string[] };
type KnowledgeEntry = S["KnowledgeItem"];
const PIN_MAX = 8;
const AVOID_MAX = 12;

/** Advanced art direction: steer a batch with entries from the art knowledge library.
 * "Build on" entries are always put in front of the study; "Keep out" entries never are. */
export function KnowledgePicker({ value, onChange }: { value: KnowledgePicks | null; onChange: (v: KnowledgePicks | null) => void }) {
  const list = useData(() => get<S["KnowledgeList"]>("/art-knowledge", { status: "active" }), []);
  const [q, setQ] = useState("");
  const picks = value ?? { pin: [], avoid: [] };
  const byKey = new Map((list.data?.items ?? []).map((i) => [i.key, i]));
  const set = (next: KnowledgePicks) => onChange(next.pin.length || next.avoid.length ? next : null);
  const toggle = (key: string, side: "pin" | "avoid") => {
    const other = side === "pin" ? "avoid" : "pin";
    const has = picks[side].includes(key);
    set({
      ...picks,
      [side]: has ? picks[side].filter((k) => k !== key) : [...picks[side], key],
      [other]: picks[other].filter((k) => k !== key),
    } as KnowledgePicks);
  };
  const needle = q.trim().toLowerCase();
  const matches: KnowledgeEntry[] = needle
    ? (list.data?.items ?? []).filter((i) => `${i.name} ${i.key} ${i.kind_label} ${i.summary}`.toLowerCase().includes(needle)).slice(0, 8)
    : [];
  const chip = (key: string, side: "pin" | "avoid") => (
    <button
      key={key}
      type="button"
      onClick={() => toggle(key, side)}
      title="Remove"
      className={cx("rounded border px-1.5 py-0.5 text-[11px]", side === "pin" ? "border-ok/50 text-ok" : "border-bad/50 text-bad")}
    >
      {byKey.get(key)?.name ?? key} ×
    </button>
  );
  return (
    <div className="space-y-2 text-xs" data-testid="knowledge-picker">
      <p className="text-mute">
        Steer the artistic reasoning with entries from the{" "}
        <Link href="/knowledge" className="text-gold hover:underline">
          art knowledge library
        </Link>
        . Without picks, the pipeline chooses what fits the brief.
      </p>
      <ErrorBox error={list.error} />
      {(picks.pin.length > 0 || picks.avoid.length > 0) && (
        <div className="space-y-1">
          {picks.pin.length > 0 && (
            <div className="flex flex-wrap items-center gap-1">
              <span className="text-mute">Build on:</span>
              {picks.pin.map((k) => chip(k, "pin"))}
            </div>
          )}
          {picks.avoid.length > 0 && (
            <div className="flex flex-wrap items-center gap-1">
              <span className="text-mute">Keep out:</span>
              {picks.avoid.map((k) => chip(k, "avoid"))}
            </div>
          )}
        </div>
      )}
      <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search principles, movements, techniques…" className={`${input} w-full`} aria-label="Search art knowledge" />
      {matches.length > 0 && (
        <ul className="divide-y divide-line/50 rounded border border-line">
          {matches.map((i) => (
            <li key={i.key} className="flex items-start justify-between gap-2 px-2 py-1">
              <span>
                <span className="text-text">{i.name}</span> <span className="text-mute">· {i.kind_label}</span>
                <span className="block text-[11px] text-mute">{i.summary}</span>
              </span>
              <span className="flex shrink-0 gap-1">
                <button
                  type="button"
                  className="text-ok hover:underline disabled:opacity-40"
                  disabled={!picks.pin.includes(i.key) && picks.pin.length >= PIN_MAX}
                  onClick={() => toggle(i.key, "pin")}
                >
                  {picks.pin.includes(i.key) ? "Unpin" : "Build on"}
                </button>
                <button
                  type="button"
                  className="text-bad hover:underline disabled:opacity-40"
                  disabled={!picks.avoid.includes(i.key) && picks.avoid.length >= AVOID_MAX}
                  onClick={() => toggle(i.key, "avoid")}
                >
                  {picks.avoid.includes(i.key) ? "Allow" : "Keep out"}
                </button>
              </span>
            </li>
          ))}
        </ul>
      )}
      <p className="text-[11px] text-mute">
        Up to {PIN_MAX} to build on and {AVOID_MAX} to keep out. Used by the artistic pipeline (Settings, Creative pipeline).
      </p>
    </div>
  );
}

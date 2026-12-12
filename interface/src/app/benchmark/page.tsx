"use client";

import Link from "next/link";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { assetUrl, get, send, type S } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Button, Card, Empty, ErrorBox, Loading, PageHeader, cx, when } from "@/components/ui";

type Summary = S["BenchmarkSummary"];
type Pair = S["BlindPair"];
type ArmStats = {
  pieces: number;
  reviewed: number;
  overall: number | null;
  criteria: Record<string, number | null>;
  spelling_ok_rate: number | null;
  defects_per_piece: number | null;
  technical_ready_rate: number | null;
  print_size_good_rate: number | null;
  concept_or_composition_repeats: number;
  distinct_concepts: number;
  votes_won: number;
  votes_lost: number;
  votes_tied: number;
  preference: number | null;
  acceptance_rate: number | null;
  calls_per_piece: number | null;
  calls_per_accepted: number | null;
  /** v2 benchmarks: what the one judge's critiques found, counted (never a score). */
  critique?: {
    pieces: number;
    strong_per_piece: number | null;
    weak_per_piece: number | null;
    major_defects_per_piece: number | null;
    ai_habits_per_piece: number | null;
    misspelled: number;
    with_text: number;
    off_direction?: number;
    with_direction?: number;
    intentional_breaks: number;
    dimensions: Record<string, Record<string, number>>;
  };
  refinements?: {
    made: number;
    kept: number;
    region_fixes: number;
    outside_unchanged_rate: number | null;
    resolved_rate: number | null;
    with_regressions: number;
  };
};
type Arms = { baseline: ArmStats; engine: ArmStats };
type Piece = {
  category: string;
  arm: "baseline" | "engine";
  id: string;
  title: string;
  asset: string | null;
  summary: string;
  counts: Record<string, number> | null;
  overall: number | null;
};
type Report = {
  id: string;
  name: string;
  status: string;
  votes: number;
  engine_mode: string;
  baseline?: string;
  engine_version?: string;
  judge?: string;
  arm_labels?: { baseline: string; engine: string };
  dimension_labels?: Record<string, string>;
  category_info?: Record<string, { label: string; brief: string }>;
  pieces?: Piece[];
  overall: Arms;
  by_category: Record<string, Arms>;
};

const pct = (v: number | null | undefined) => (v == null ? "–" : `${Math.round(v * 100)}%`);
const num = (v: number | null | undefined) => (v == null ? "–" : String(v));

type Row = { label: string; get: (a: ArmStats) => number | null; show: (v: number | null) => string; higher: boolean };

/** Rows: label, how to show, and whether higher is better (for the highlight). */
const ROWS: Row[] = [
  { label: "Blind preference (your votes)", get: (a) => a.preference, show: pct, higher: true },
  { label: "Art director score /10", get: (a) => a.overall, show: num, higher: true },
  { label: "Originality", get: (a) => a.criteria.originality ?? null, show: num, higher: true },
  { label: "Aesthetic quality", get: (a) => a.criteria.aesthetic ?? null, show: num, higher: true },
  { label: "Composition", get: (a) => a.criteria.composition ?? null, show: num, higher: true },
  { label: "Emotional impact", get: (a) => a.criteria.emotional_impact ?? null, show: num, higher: true },
  { label: "Typography", get: (a) => a.criteria.typography ?? null, show: num, higher: true },
  { label: "Follows the brief", get: (a) => a.criteria.brief_compliance ?? null, show: num, higher: true },
  { label: "Lettering spelled right", get: (a) => a.spelling_ok_rate, show: pct, higher: true },
  { label: "Defects per piece", get: (a) => a.defects_per_piece, show: num, higher: false },
  { label: "Repeats an earlier idea or layout", get: (a) => a.concept_or_composition_repeats, show: pct, higher: false },
  { label: "Production checks passed", get: (a) => a.technical_ready_rate, show: pct, higher: true },
  { label: "Accepted by you (shortlisted, favourite, 4-5 stars)", get: (a) => a.acceptance_rate, show: pct, higher: true },
  { label: "AI calls per piece", get: (a) => a.calls_per_piece, show: num, higher: false },
  { label: "AI calls per accepted piece", get: (a) => a.calls_per_accepted, show: num, higher: false },
];

/** v2 benchmarks: counts from one judge's observation-based critiques, never a score. */
const ROWS_V2: Row[] = [
  { label: "Blind preference (your votes)", get: (a) => a.preference, show: pct, higher: true },
  { label: "Strong findings per piece", get: (a) => a.critique?.strong_per_piece ?? null, show: num, higher: true },
  { label: "Weak findings per piece", get: (a) => a.critique?.weak_per_piece ?? null, show: num, higher: false },
  { label: "Major defects per piece", get: (a) => a.critique?.major_defects_per_piece ?? null, show: num, higher: false },
  { label: "Familiar AI-art habits per piece", get: (a) => a.critique?.ai_habits_per_piece ?? null, show: num, higher: false },
  { label: "Misspelled lettering (pieces)", get: (a) => a.critique?.misspelled ?? null, show: num, higher: false },
  { label: "Missed its art direction (pieces checked against one)", get: (a) => (a.critique?.with_direction ? (a.critique?.off_direction ?? null) : null), show: num, higher: false },
  { label: "Intentional rule breaks noticed", get: (a) => a.critique?.intentional_breaks ?? null, show: num, higher: true },
  { label: "Repeats an earlier idea or layout", get: (a) => a.concept_or_composition_repeats, show: pct, higher: false },
  { label: "Production checks passed", get: (a) => a.technical_ready_rate, show: pct, higher: true },
  { label: "Accepted by you (shortlisted, favourite, 4-5 stars)", get: (a) => a.acceptance_rate, show: pct, higher: true },
  { label: "Automatic fixes made", get: (a) => a.refinements?.made ?? null, show: num, higher: false },
  { label: "Fixes the judge says worked", get: (a) => a.refinements?.resolved_rate ?? null, show: pct, higher: true },
  { label: "Region fixes that left the rest untouched", get: (a) => a.refinements?.outside_unchanged_rate ?? null, show: pct, higher: true },
  { label: "AI calls per piece", get: (a) => a.calls_per_piece, show: num, higher: false },
  { label: "AI calls per accepted piece", get: (a) => a.calls_per_accepted, show: num, higher: false },
];

const DEFAULT_LABELS = { baseline: "Old prompts", engine: "New engine" };

function Table({ data, v2, labels }: { data: Arms; v2: boolean; labels: { baseline: string; engine: string } }) {
  return (
    <table className="w-full text-xs">
      <thead>
        <tr className="text-mute">
          <th className="text-left font-normal" />
          <th className="text-right font-normal">{labels.baseline}</th>
          <th className="text-right font-normal">{labels.engine}</th>
        </tr>
      </thead>
      <tbody>
        {(v2 ? ROWS_V2 : ROWS).map((r) => {
          const b = r.get(data.baseline);
          const e = r.get(data.engine);
          const better = b != null && e != null && b !== e ? ((e > b) === r.higher ? "engine" : "baseline") : null;
          return (
            <tr key={r.label} className="border-t border-line/50">
              <td className="py-0.5 text-mute">{r.label}</td>
              <td className={cx("text-right", better === "baseline" && "text-ok")}>{r.show(b)}</td>
              <td className={cx("text-right", better === "engine" && "text-ok")}>{r.show(e)}</td>
            </tr>
          );
        })}
        <tr className="border-t border-line/50">
          <td className="py-0.5 text-mute">Pieces (reviewed)</td>
          <td className="text-right">
            {data.baseline.pieces} ({data.baseline.reviewed})
          </td>
          <td className="text-right">
            {data.engine.pieces} ({data.engine.reviewed})
          </td>
        </tr>
      </tbody>
    </table>
  );
}

const ASSESSMENTS = ["strong", "works", "mixed", "weak"] as const;

/** How each dimension was judged across an arm's pieces: counts of strong / works / mixed / weak. */
function Dimensions({ data, names, labels }: { data: Arms; names: Record<string, string>; labels: { baseline: string; engine: string } }) {
  const cell = (a: ArmStats, dim: string) => {
    const d = a.critique?.dimensions?.[dim];
    if (!d) return "–";
    return ASSESSMENTS.map((k) => d[k] ?? 0).join(" / ");
  };
  return (
    <table className="w-full text-xs">
      <thead>
        <tr className="text-mute">
          <th className="text-left font-normal">Strong / works / mixed / weak</th>
          <th className="text-right font-normal">{labels.baseline}</th>
          <th className="text-right font-normal">{labels.engine}</th>
        </tr>
      </thead>
      <tbody>
        {Object.entries(names).map(([dim, label]) => (
          <tr key={dim} className="border-t border-line/50">
            <td className="py-0.5 text-mute">{label}</td>
            <td className="text-right tabular-nums">{cell(data.baseline, dim)}</td>
            <td className="text-right tabular-nums">{cell(data.engine, dim)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** The evidence behind the counts: every piece of a category, side by side, with what its critique said. */
function Evidence({ pieces, labels }: { pieces: Piece[]; labels: { baseline: string; engine: string } }) {
  return (
    <div className="mt-2 grid grid-cols-2 gap-3">
      {(["baseline", "engine"] as const).map((arm) => (
        <div key={arm} className="space-y-2">
          <div className="text-xs text-gold">{labels[arm]}</div>
          {pieces
            .filter((p) => p.arm === arm)
            .map((p) => (
              <Link key={p.id} href={`/artwork?id=${p.id}`} className="block rounded border border-line p-2 hover:border-gold/60">
                {p.asset && <img src={assetUrl(p.asset)} alt={p.title} className="art-surface aspect-square w-full rounded object-contain" />}
                <div className="mt-1 text-xs text-text">{p.title}</div>
                {p.summary && <div className="text-xs text-mute">{p.summary}</div>}
                {p.counts && (
                  <div className="mt-1 text-[11px] text-mute">
                    {p.counts.strong ?? 0} strong · {p.counts.weak ?? 0} weak · {p.counts.major_defects ?? 0} major defects · {p.counts.ai_habits ?? 0} AI habits
                  </div>
                )}
              </Link>
            ))}
        </div>
      ))}
    </div>
  );
}

function Voting({ id, onVoted }: { id: string; onVoted: () => void }) {
  const { operator } = useOperator();
  const pair = useData(() => (operator ? get<Pair | null>(`/benchmarks/${id}/pair`, { actor: operator }) : Promise.resolve(null)), [id, operator]);
  const act = useAction();
  if (!operator) return <p className="text-sm text-mute">Pick your name first to vote.</p>;
  if (pair.loading) return <Loading />;
  const p = pair.data;
  if (!p) return <p className="text-sm text-ok">You have judged every pair. The numbers are below.</p>;
  const vote = (choice: "left" | "right" | "tie") =>
    act.run(async () => {
      pair.setData(await send<Pair | null>("POST", `/benchmarks/${id}/vote`, { actor: operator, left_id: p.left_id, right_id: p.right_id, choice }));
      onVoted();
    });
  return (
    <div data-testid="blind-pair">
      <ErrorBox error={act.error} />
      <p className="mb-2 text-sm">
        <span className="text-gold">{p.category_label}</span>: which design is better? <span className="text-mute">({p.remaining} left; which system made which stays hidden)</span>
      </p>
      {p.brief && <p className="mb-2 text-xs text-mute">Both were made from this brief: {p.brief}</p>}
      <div className="grid grid-cols-2 gap-3">
        {(["left", "right"] as const).map((side) => (
          <button
            key={side}
            type="button"
            disabled={act.busy}
            onClick={() => void vote(side)}
            className="rounded-lg border border-line p-2 hover:border-gold"
            aria-label={`The ${side} one is better`}
          >
            <img src={assetUrl(side === "left" ? p.left_asset : p.right_asset)} alt={`${side} design`} className="art-surface aspect-square w-full rounded object-contain" />
            <div className="mt-1 text-xs text-mute">This one</div>
          </button>
        ))}
      </div>
      <div className="mt-2 text-center">
        <Button disabled={act.busy} onClick={() => void vote("tie")}>
          About the same
        </Button>
      </div>
    </div>
  );
}

function Detail({ id }: { id: string }) {
  const rep = useData(() => get<Report>(`/benchmarks/${id}`), [id]);
  const [show, setShow] = useState(false);
  if (rep.loading) return <Loading />;
  if (!rep.data) return <ErrorBox error={rep.error} />;
  const r = rep.data;
  const v2 = r.engine_version === "v2";
  const labels = r.arm_labels ?? DEFAULT_LABELS;
  return (
    <div className="grid max-w-4xl gap-4">
      <Card title={`Judge blind: ${r.name}`}>
        <Voting id={id} onVoted={() => void rep.reload()} />
      </Card>
      <Card title="Results" right={<span className="text-xs text-mute">{r.votes} votes · engine mode {r.engine_mode.replaceAll("_", " ")} · {r.status}</span>}>
        {!show ? (
          <div className="text-sm text-mute">
            Vote first so the numbers do not sway you.{" "}
            <button type="button" className="text-gold hover:underline" onClick={() => setShow(true)}>
              Show results anyway
            </button>
          </div>
        ) : (
          <div className="space-y-4">
            <Table data={r.overall} v2={v2} labels={labels} />
            {v2 ? (
              <p className="text-xs text-mute">
                Both systems got the same briefs and the same number of images. Every piece was critiqued by the same judge ({r.judge || "one critic"}), which describes what it
                sees and gives no score: the rows count its findings. Your blind votes decide; the counts explain. More AI calls are only worth it if the pieces are better.
              </p>
            ) : (
              <p className="text-xs text-mute">
                Both systems got the same directions and the same number of images. Scores come from the same art director review for both. More AI calls are only worth it if the
                pieces are better: compare the last two rows with the quality rows.
              </p>
            )}
            {v2 && r.dimension_labels && (
              <details>
                <summary className="cursor-pointer text-xs text-gold">How each dimension was judged</summary>
                <Dimensions data={r.overall} names={r.dimension_labels} labels={labels} />
              </details>
            )}
            {Object.entries(r.by_category).map(([cat, d]) => (
              <details key={cat}>
                <summary className="cursor-pointer text-xs text-gold">{r.category_info?.[cat]?.label ?? cat.replaceAll("_", " ")}</summary>
                {r.category_info?.[cat]?.brief && <p className="my-1 text-xs text-mute">Brief: {r.category_info[cat].brief}</p>}
                <Table data={d} v2={v2} labels={labels} />
                {r.pieces && r.pieces.some((p) => p.category === cat) && <Evidence pieces={r.pieces.filter((p) => p.category === cat)} labels={labels} />}
              </details>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}

function Page() {
  const params = useSearchParams();
  const id = params.get("id");
  const list = useData(() => get<Summary[]>("/benchmarks"), []);
  return (
    <div>
      <PageHeader
        title="Design benchmark"
        intro="An earlier way of making art against a newer one, on the same briefs with the same number of images. Judge pairs without knowing which is which; the numbers come after."
      />
      {id ? (
        <Detail id={id} />
      ) : list.loading ? (
        <Loading />
      ) : (list.data?.length ?? 0) === 0 ? (
        <Empty>No benchmark yet. One is started from the command line: benchmark create, then benchmark run.</Empty>
      ) : (
        <div className="grid max-w-4xl gap-2">
          {list.data!.map((b) => (
            <Link key={b.id} href={`/benchmark?id=${b.id}`} className="rounded-lg border border-line bg-panel p-3 text-sm hover:border-gold/60">
              <div className="text-text">{b.name}</div>
              <div className="text-xs text-mute">
                {b.arm_labels ? `${b.arm_labels.baseline} vs ${b.arm_labels.engine} · ` : ""}
                {b.categories.length} categories · {b.pieces} pieces · {b.votes} votes · {b.status} · {when(b.created_at)}
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}

export default function BenchmarkPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Page />
    </Suspense>
  );
}

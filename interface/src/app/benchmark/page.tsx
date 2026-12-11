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
};
type Report = {
  id: string;
  name: string;
  status: string;
  votes: number;
  engine_mode: string;
  overall: { baseline: ArmStats; engine: ArmStats };
  by_category: Record<string, { baseline: ArmStats; engine: ArmStats }>;
};

const pct = (v: number | null | undefined) => (v == null ? "–" : `${Math.round(v * 100)}%`);
const num = (v: number | null | undefined) => (v == null ? "–" : String(v));

/** Rows: label, how to show, and whether higher is better (for the highlight). */
const ROWS: { label: string; get: (a: ArmStats) => number | null; show: (v: number | null) => string; higher: boolean }[] = [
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

function Table({ data }: { data: { baseline: ArmStats; engine: ArmStats } }) {
  return (
    <table className="w-full text-xs">
      <thead>
        <tr className="text-mute">
          <th className="text-left font-normal" />
          <th className="text-right font-normal">Old prompts</th>
          <th className="text-right font-normal">New engine</th>
        </tr>
      </thead>
      <tbody>
        {ROWS.map((r) => {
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
            <Table data={r.overall} />
            <p className="text-xs text-mute">
              Both systems got the same directions and the same number of images. Scores come from the same art director review for both. More AI calls are only worth it if the
              pieces are better: compare the last two rows with the quality rows.
            </p>
            {Object.entries(r.by_category).map(([cat, d]) => (
              <details key={cat}>
                <summary className="cursor-pointer text-xs text-gold">{cat.replaceAll("_", " ")}</summary>
                <Table data={d} />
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
        intro="The old art prompts against the new creative engine, on the same directions with the same number of images. Judge pairs without knowing which is which; the numbers come after."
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

"use client";

import { ReadButtons } from "@/components/Notify";
import Link from "next/link";
import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { assetUrl, get, send, type GenConfig, type ItemRef, type RunDetail, type RunSummary, type StartedRun } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { GenerationControl } from "@/components/GenerationControl";
import { Badge, Button, Card, ErrorBox, Loading, PageHeader, cx, fullTime } from "@/components/ui";
import { RunList, runTone } from "@/components/Runs";

function RunView({ id }: { id: string }) {
  const run = useData(() => get<RunDetail>(`/generation/runs/${id}`), [id], 5000);
  const { operator } = useOperator();
  const act = useAction();
  const r = run.data;
  if (!r) return run.error ? <ErrorBox error={run.error} /> : <Loading />;
  const summary = r.summary as { slices?: { output_type: string; count: number; made?: number; excluded?: number; status?: string }[]; unsatisfied?: string[] };
  return (
    <Card title="Run" right={<Badge tone={runTone(r.status)}>{r.status}</Badge>}>
      <div className="text-xs text-mute">
        {r.requested_by} · {r.origin} · recorded {fullTime(r.created_at)}
        {r.finished_at ? ` · finished ${fullTime(r.finished_at)}` : ""}
        {r.project_id && (
          <>
            {" · "}
            <Link href={`/projects?id=${r.project_id}`} className="text-gold hover:underline">
              project
            </Link>
          </>
        )}
      </div>
      {r.waiting && (
        <p className="mt-2 rounded border border-gold/60 px-2 py-1 text-xs text-gold" data-testid="run-waiting">
          {r.waiting}. This run starts by itself when that ends.
        </p>
      )}
      {r.failure_reason && (
        <p className="mt-2 rounded border border-warn/60 px-2 py-1 text-xs text-warn" data-testid="run-failure-reason">
          {r.failure_reason}
        </p>
      )}
      <ErrorBox error={act.error} />
      {["queued", "partial", "stopped"].includes(r.status) && !r.waiting && (
        <Button
          small
          tone="gold"
          disabled={!operator || act.busy}
          onClick={() =>
            act.run(async () => {
              await send<StartedRun>("POST", `/generation/runs/${id}/start`, { actor: operator });
              await run.reload();
            })
          }
        >
          {r.status === "queued" ? "Start this run" : "Resume (makes only what is missing)"}
        </Button>
      )}
      {r.conflict_list.length > 0 && (
        <ul className="mt-2 space-y-1 text-xs">
          {r.conflict_list.map((c, i) => (
            <li key={i} className="rounded border border-warn/60 px-2 py-1 text-warn">
              ⚠ {String(c.message ?? c.kind)}
            </li>
          ))}
        </ul>
      )}
      {summary.slices && (
        <table className="mt-3 w-full text-xs">
          <tbody>
            {summary.slices.map((s, i) => (
              <tr key={i} className="border-t border-line/40">
                <td className="py-1">{s.output_type.replaceAll("_", " ")}</td>
                <td>asked {s.count}</td>
                <td>made {s.made ?? 0}</td>
                <td>excluded {s.excluded ?? 0}</td>
                <td className="text-mute">{s.status}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {summary.unsatisfied?.map((u, i) => (
        <p key={i} className="mt-1 text-xs text-warn">
          Not satisfied: {u}
        </p>
      ))}
      <div className="mt-3 grid grid-cols-2 gap-2 md:grid-cols-4" data-testid="run-outputs">
        {r.outputs.map((o) => (
          <Link
            key={o.id}
            href={o.kind === "artwork" ? `/artwork?id=${o.id}` : o.kind === "idea" ? `/ideas/view?id=${o.id}` : o.kind === "brand" ? `/brands?id=${o.id}` : o.kind === "asset" ? `/studio?asset=${o.id}` : `/universes?id=${o.id}`}
            className={cx("rounded border p-1 text-[11px] hover:border-gold/60", o.state === "quarantined" ? "border-bad/60" : "border-line")}
          >
            {o.thumbnail_asset_id && <img src={assetUrl(o.thumbnail_asset_id)} alt="" className="art-surface aspect-square w-full object-cover" loading="lazy" />}
            <div className="truncate">{o.title}</div>
            <div className="text-mute">
              {o.output_type.replaceAll("_", " ")} · {o.novelty.replaceAll("_", " ")}
              {o.state !== "accepted" && <span className={o.state === "quarantined" ? "text-bad" : "text-warn"}> · {o.state.replace("_", " ")}</span>}
            </div>
          </Link>
        ))}
      </div>
      {r.violations.length > 0 && (
        <details className="mt-3 text-xs" open>
          <summary className="cursor-pointer text-gold">Exclusion checks that found something ({r.violations.length})</summary>
          <ul className="mt-1 space-y-1">
            {r.violations.map((v) => (
              <li key={v.id} className="text-mute">
                <Badge tone={v.action === "allowed" ? "plain" : "bad"}>{v.action.replace("_", " ")}</Badge> {v.stage} · {v.severity} · <span className="text-text">{v.subject}</span>: {v.detail}
              </li>
            ))}
          </ul>
        </details>
      )}
      <details className="mt-3 text-xs text-mute">
        <summary className="cursor-pointer hover:text-gold">Exact configuration and resolved constraints</summary>
        <pre className="mt-1 max-h-80 overflow-auto whitespace-pre-wrap">{JSON.stringify({ config: r.config, resolved: r.resolved }, null, 1)}</pre>
      </details>
    </Card>
  );
}

function initialFrom(params: URLSearchParams): { cfg: GenConfig; action: string | null } {
  const cfg: GenConfig = {};
  const project = params.get("project");
  if (project) cfg.project_id = project;
  const similar: ItemRef[] = [
    ...params.getAll("artwork").map((id) => ({ kind: "artwork" as const, id })),
    ...params.getAll("idea").map((id) => ({ kind: "idea" as const, id })),
  ];
  if (similar.length === 1 && params.get("source") !== "0") cfg.source = similar[0];
  if (similar.length) cfg.similar_to = similar;
  const brand = params.get("brand");
  if (brand) {
    cfg.brand_id = brand;
    cfg.add_to_brand = true;
  }
  const members = params.getAll("member");
  if (members.length) cfg.reference_member_ids = members;
  return { cfg, action: params.get("action") };
}

function Generate() {
  const params = useSearchParams();
  const runId = params.get("run");
  const runs = useData(() => get<RunSummary[]>("/generation/runs"), [], 8000);
  const { cfg, action } = initialFrom(params);
  return (
    <div>
      <PageHeader
        title="Runs and all controls"
        intro="Every run and its results, and every generation setting in one place. For a simpler start, use Create. Exclusions always apply."
        actions={
          <>
            <ReadButtons items={[]} section="areas" />
            <Link href="/exclusions" className="text-sm text-gold hover:underline">
              Exclusions and quarantine
            </Link>
            <Link href="/create" className="text-sm text-gold hover:underline">
              Simple start (Create)
            </Link>
          </>
        }
      />
      <div className="grid gap-4 xl:grid-cols-[1fr_480px]">
        <Card>
          <GenerationControl key={params.toString()} initial={cfg} action={action} onStarted={() => void runs.reload()} />
        </Card>
        <div className="space-y-4">
          {runId && <RunView id={runId} />}
          <Card title="Recent runs">
            <ErrorBox error={runs.error} />
            {runs.data ? <RunList runs={runs.data} /> : <Loading />}
          </Card>
        </div>
      </div>
    </div>
  );
}

export default function GeneratePage() {
  return (
    <Suspense fallback={<Loading />}>
      <Generate />
    </Suspense>
  );
}

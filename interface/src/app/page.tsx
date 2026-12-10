"use client";

import Link from "next/link";
import { useState } from "react";
import { get, send, type Activity, type IdeaPage, type Job, type Metrics, type Status } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import {
  Badge,
  Button,
  Card,
  ErrorBox,
  IdeaCard,
  LANE_LABEL,
  LAYER_LABEL,
  Loading,
  PageHeader,
  ReasonForm,
  Stat,
  input,
  when,
} from "@/components/ui";
import { ActivityCard } from "@/components/Activity";

function pct(x: number) {
  return `${Math.round(x * 100)}%`;
}

export default function CommandCenter() {
  const { operator } = useOperator();
  const status = useData(() => get<Status>("/status"), [], 8000);
  const metrics = useData(() => get<Metrics>("/metrics", { hours: 24 * 7 }), [], 60000);
  const recent = useData(() => get<IdeaPage>("/ideas", { limit: 6 }), [], 30000);
  const jobs = useData(() => get<Job[]>("/jobs"), [], 4000);
  const activity = useData(() => get<Activity>("/activity"), [], 5000);
  const act = useAction();
  const [count, setCount] = useState(30);

  const control = (action: string, reason: string) =>
    act.run(async () => status.setData(await send<Status>("POST", "/control", { actor: operator, action, reason })));
  const startJob = (kind: "generate" | "visualize") =>
    act.run(async () => {
      await send<Job>("POST", "/jobs", { actor: operator, kind, count: kind === "generate" ? count : Math.min(count, 10) });
      await jobs.reload();
    });

  const s = status.data;
  if (!s) return status.error ? <ErrorBox error={status.error} /> : <Loading />;
  const running = jobs.data?.find((j) => j.state === "running");
  const lanes = Object.entries(s.by_lane);
  const laneTotal = lanes.reduce((a, [, n]) => a + n, 0) || 1;
  const m = metrics.data;

  return (
    <div>
      <PageHeader
        title="Command Center"
        intro="What the factory is doing, what needs you, and the controls to start, pause or stop it."
      />
      <ErrorBox error={act.error} />
      <ActivityCard activity={activity.data} error={activity.error} />

      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Factory controls" className="lg:col-span-2">
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-sm text-mute">Status</span>
            <Badge tone={s.mode === "running" ? "ok" : "bad"}>{s.mode.toUpperCase()}</Badge>
            <span className="text-xs text-mute">
              since {when(s.mode_changed_at)} by {s.mode_changed_by} ({s.mode_reason})
            </span>
          </div>
          <div className="mt-4 flex flex-wrap gap-2">
            {s.mode === "running" ? (
              <>
                <ReasonForm label="Pause" placeholder="Why pause?" busy={act.busy || !operator} onSubmit={(r) => control("pause", r)} />
                <ReasonForm label="Stop" placeholder="Why stop?" busy={act.busy || !operator} onSubmit={(r) => control("stop", r)} />
              </>
            ) : (
              <ReasonForm label="Resume" tone="gold" placeholder="Why resume?" busy={act.busy || !operator} onSubmit={(r) => control("resume", r)} />
            )}
            <ReasonForm
              label="Emergency stop"
              tone="danger"
              placeholder="What happened?"
              busy={act.busy || !operator || s.mode === "emergency"}
              onSubmit={(r) => control("emergency", r)}
            />
          </div>
          <p className="mt-3 text-xs text-mute">
            Pause lets running steps finish. Stop also cancels runs at their next step and ends a run started here. Emergency stop
            also aborts calls in flight. A call already sent to a provider may still complete (and count against limits).
          </p>
          {s.operations_active > 0 && (
            <p className="mt-2 text-xs text-warn">{s.operations_active} AI call(s) reserved or in flight right now.</p>
          )}

          <div className="gold-rule my-5 opacity-30" />
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-[0.14em] text-gold">Run the factory</h3>
          {running ? (
            <div className="text-sm">
              <div className="flex items-center gap-3">
                <Badge tone="gold">running</Badge>
                <span>
                  {running.kind} {running.count} · started {when(running.started_at)} by {running.actor}
                </span>
                <Button small tone="danger" onClick={() => act.run(async () => { await send("POST", `/jobs/${running.id}/cancel`, { actor: operator }); await jobs.reload(); })}>
                  Cancel
                </Button>
              </div>
              <pre className="mt-3 max-h-48 overflow-auto rounded-md border border-line bg-ink p-2 text-[11px] leading-relaxed text-mute">
                {running.log_tail.join("\n") || "Starting…"}
              </pre>
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <input
                type="number"
                min={1}
                max={500}
                value={count}
                onChange={(e) => setCount(Math.max(1, Math.min(500, Number(e.target.value) || 1)))}
                className={`${input} w-24`}
              />
              <Button tone="gold" disabled={!operator || act.busy || s.mode !== "running"} onClick={() => startJob("generate")}>
                Generate ideas
              </Button>
              <Button disabled={!operator || act.busy || s.mode !== "running"} onClick={() => startJob("visualize")} title="Up to 10 images per run">
                Make visuals ({Math.min(count, 10)})
              </Button>
              <span className="text-xs text-mute">
                Uses your Claude and ChatGPT plan sign-ins on this computer. Never a paid API.
              </span>
            </div>
          )}
          {jobs.data && jobs.data.filter((j) => j.state !== "running").length > 0 && (
            <ul className="mt-3 space-y-1 text-xs text-mute">
              {jobs.data
                .filter((j) => j.state !== "running")
                .slice(0, 3)
                .map((j) => (
                  <li key={j.id}>
                    <Badge tone={j.state === "finished" ? "ok" : j.state === "failed" ? "bad" : "warn"}>
                      {j.state === "failed" && j.exit_code === 2 ? "stopped early" : j.state}
                    </Badge>{" "}
                    {j.kind} {j.count} by {j.actor}, {when(j.finished_at)}
                    {j.log_tail.length > 0 && (
                      <span className={j.state === "finished" ? "" : "text-bad"}> · {j.log_tail.at(-1)}</span>
                    )}
                  </li>
                ))}
            </ul>
          )}
        </Card>

        <Card title="Needs you">
          <Link href="/review" className="block rounded-md border border-line bg-coal p-3 hover:border-gold/60">
            <div className="text-3xl font-semibold text-gold-hi">{s.review_waiting}</div>
            <div className="text-sm text-mute">ideas waiting for review</div>
            <div className="mt-1 text-xs text-mute">
              {s.review_added_7d} of {s.review_capacity} review slots used this week
            </div>
          </Link>
          <div className="mt-3 space-y-2 text-sm">
            {s.gates.map((g) => (
              <div key={g.backend} className="flex items-center justify-between">
                <span>{g.backend === "claude_cli" ? "Claude plan" : g.backend === "codex_cli" ? "ChatGPT plan (images)" : g.backend}</span>
                <Badge tone={g.state === "open" ? "ok" : "warn"}>
                  {g.state === "open" ? "available" : g.until ? `waiting until ${new Date(g.until).toLocaleTimeString()}` : "paused"}
                </Badge>
              </div>
            ))}
            {s.unsorted > 0 && <div className="text-xs text-warn">{s.unsorted} ideas have no category yet.</div>}
          </div>
        </Card>
      </div>

      <div className="mt-4 grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Ideas" value={s.ideas_active} hint={`${s.ideas_duplicate} duplicates kept, ${s.ideas_archived} archived`} />
        <Stat label="Categories" value={s.themes_active} hint="found by the factory itself" />
        <Stat label="Visuals" value={s.assets} />
        <Stat
          label="Distinct this week"
          value={m ? `${m.distinct} / ${m.generated}` : "…"}
          hint={m ? `${pct(m.distinctness_rate)} genuinely distinct` : undefined}
        />
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card title="Pipeline layers">
          {Object.entries(s.by_layer).map(([layer, n]) => (
            <div key={layer} className="flex items-center justify-between border-b border-line/50 py-1.5 text-sm last:border-0">
              <span>{LAYER_LABEL[layer] ?? layer}</span>
              <span className="text-gold">{n}</span>
            </div>
          ))}
        </Card>
        <Card title="Exploration lanes">
          {lanes.map(([lane, n]) => (
            <div key={lane} className="mb-2">
              <div className="flex justify-between text-sm">
                <span>{LANE_LABEL[lane] ?? lane}</span>
                <span className="text-mute">
                  {n} · {pct(n / laneTotal)}
                </span>
              </div>
              <div className="mt-1 h-1.5 rounded bg-coal">
                <div className="h-1.5 rounded bg-gold" style={{ width: pct(n / laneTotal) }} />
              </div>
            </div>
          ))}
          <p className="mt-2 text-xs text-mute">Target split 35 / 30 / 35.</p>
        </Card>
        <Card title="Creative health, last 7 days">
          {m ? (
            <dl className="grid grid-cols-2 gap-y-1.5 text-sm">
              <dt className="text-mute">Duplication</dt>
              <dd>{pct(m.duplication_rate)}</dd>
              <dt className="text-mute">Variety (0 to 1)</dt>
              <dd>{m.mean_pairwise_distance?.toFixed(2) ?? "—"}</dd>
              <dt className="text-mute">Category spread</dt>
              <dd>{m.theme_entropy_bits.toFixed(2)} bits</dd>
              <dt className="text-mute">Facet coverage</dt>
              <dd>{pct(m.facet_grid_coverage)}</dd>
              <dt className="text-mute">AI calls</dt>
              <dd>{m.generation_calls}</dd>
              <dt className="text-mute">Items rejected by validation</dt>
              <dd>{m.generation_failures}</dd>
              <dt className="text-mute">Metered spend</dt>
              <dd>${Number(m.metered_usd).toFixed(2)}</dd>
            </dl>
          ) : (
            <Loading what="Measuring" />
          )}
        </Card>
      </div>

      <Card title="Newest ideas" className="mt-4" right={<Link href="/ideas" className="text-xs text-gold hover:underline">Open library</Link>}>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {recent.data?.items.map((i) => <IdeaCard key={i.id} idea={i} />)}
        </div>
      </Card>

      <Card title="Recent control changes" className="mt-4">
        {s.recent_controls.length === 0 ? (
          <p className="text-sm text-mute">None yet.</p>
        ) : (
          <ul className="space-y-1 text-sm">
            {s.recent_controls.map((c, i) => (
              <li key={i} className="text-mute">
                <span className="text-text">{c.actor}</span> {c.from_mode} → <span className="text-text">{c.to_mode}</span>: {c.reason}{" "}
                <span className="text-xs">({when(c.at)})</span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

"use client";

import { SectionNotifications } from "@/components/Notify";
import { useState } from "react";
import { get, send, type Execution, type S } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Badge, Button, Card, ErrorBox, Loading, PageHeader, ReasonForm, fullTime, input, when } from "@/components/ui";

const BACKEND_LABEL: Record<string, string> = {
  claude_cli: "Claude Code on your Claude plan",
  codex_cli: "Codex on your ChatGPT plan (images)",
};
const WORKFLOW_LABEL: Record<string, string> = {
  raw_discovery: "Idea discovery",
  theme_curation: "Category curation",
  visual_concept: "Visual concepts",
};
const EFFORTS = ["", "low", "medium", "high", "xhigh", "max"];
// Codex picks its own built-in image model; the factory can't choose it.
const FIXED_MODEL = new Set(["codex_cli"]);

function RouteEditor({ r, onSaved }: { r: S["RouteRow"]; onSaved: (e: Execution) => void }) {
  const { operator } = useOperator();
  const act = useAction();
  const [model, setModel] = useState(r.model);
  const [effort, setEffort] = useState(r.effort ?? "");
  const [timeout, setTimeoutS] = useState(r.timeout_s);
  const conc = r.max_concurrency;
  const dirty = model !== r.model || effort !== (r.effort ?? "") || timeout !== r.timeout_s;
  return (
    <tr className="border-t border-line/60 align-top">
      <td className="py-2 pr-3">
        <div>{WORKFLOW_LABEL[r.workflow] ?? r.workflow}</div>
        <div className="text-[11px] text-mute">{r.workflow}</div>
      </td>
      <td className="py-2 pr-3 text-mute">{BACKEND_LABEL[r.primary_backend] ?? r.primary_backend}</td>
      {FIXED_MODEL.has(r.primary_backend) ? (
        <>
          <td className="py-2 pr-3 text-mute" title="Chosen by Codex; not configurable">
            {r.model}
          </td>
          <td className="py-2 pr-3 text-mute">{r.effort ?? "default"}</td>
        </>
      ) : (
        <>
          <td className="py-2 pr-3">
            <input value={model} onChange={(e) => setModel(e.target.value)} className={`${input} w-36`} />
          </td>
          <td className="py-2 pr-3">
            <select value={effort} onChange={(e) => setEffort(e.target.value)} className={input}>
              {EFFORTS.map((x) => (
                <option key={x} value={x}>
                  {x || "default"}
                </option>
              ))}
            </select>
          </td>
        </>
      )}
      <td className="py-2 pr-3">
        <input type="number" min={30} max={3600} value={timeout} onChange={(e) => setTimeoutS(Number(e.target.value))} className={`${input} w-20`} />
      </td>
      <td className="py-2 pr-3 text-mute" title="Runs make one call at a time; parallel calls are not built yet">
        {r.max_concurrency}
      </td>
      <td className="py-2 pr-3">{r.allow_automatic_fallback ? <Badge tone="warn">on</Badge> : <Badge tone="ok">off</Badge>}</td>
      <td className="py-2">
        <Button
          small
          tone="gold"
          disabled={!dirty || !operator || act.busy}
          onClick={() =>
            act.run(async () =>
              onSaved(
                await send<Execution>("PUT", `/execution/routes/${r.workflow}`, {
                  actor: operator,
                  model,
                  effort: effort || null,
                  timeout_s: timeout,
                  max_concurrency: conc,
                }),
              ),
            )
          }
        >
          Save
        </Button>
        <div className="mt-1 text-[11px] text-mute">
          {r.updated_by}, {when(r.updated_at)}
        </div>
        {act.error && <div className="mt-1 max-w-48 text-[11px] text-bad">{act.error}</div>}
      </td>
    </tr>
  );
}

function ShareEditor({ h, onSaved }: { h: S["Headroom"]; onSaved: (e: Execution) => void }) {
  const { operator } = useOperator();
  const act = useAction();
  const pct = (x: number) => Math.round(x * 100);
  const [five, setFive] = useState(pct(h.five_hour));
  const [week, setWeek] = useState(pct(h.seven_day));
  const ok = (x: number) => Number.isFinite(x) && x >= 10 && x <= 95;
  const dirty = five !== pct(h.five_hour) || week !== pct(h.seven_day);
  const field = (label: string, value: number, set: (n: number) => void, testid: string) => (
    <label className="flex items-center gap-2 text-sm">
      <span className="w-36 text-mute">{label}</span>
      <input
        type="number"
        min={10}
        max={95}
        step={5}
        value={Number.isNaN(value) ? "" : value}
        onChange={(e) => set(e.target.valueAsNumber)}
        className={`${input} w-20`}
        data-testid={testid}
      />
      <span className="text-mute">%</span>
    </label>
  );
  return (
    <div data-testid="claude-share">
      <p className="mb-2 text-[11px] text-mute">
        The factory pauses itself when your Claude usage reaches these shares and starts again when the window resets. The rest is left for your own Claude use. Paid
        extra usage stays off either way.
      </p>
      <div className="grid gap-1">
        {field("Each 5-hour window", five, setFive, "share-five-hour")}
        {field("Each week", week, setWeek, "share-seven-day")}
      </div>
      <div className="mt-2 flex items-center gap-2">
        <Button
          small
          tone="gold"
          disabled={!dirty || !ok(five) || !ok(week) || !operator || act.busy}
          onClick={() =>
            act.run(async () =>
              onSaved(await send<Execution>("PUT", "/execution/headroom", { actor: operator, five_hour: five / 100, seven_day: week / 100 })),
            )
          }
        >
          Save shares
        </Button>
        {(!ok(five) || !ok(week)) && <span className="text-[11px] text-bad">Pick 10% to 95%.</span>}
      </div>
      {act.error && <div className="mt-1 text-[11px] text-bad">{act.error}</div>}
    </div>
  );
}

export default function ExecutionPage() {
  const e = useData(() => get<Execution>("/execution"), [], 15000);
  const { operator } = useOperator();
  const act = useAction();
  const d = e.data;
  if (!d) return e.error ? <ErrorBox error={e.error} /> : <Loading />;

  return (
    <div>
      <PageHeader
        title="AI Execution and Providers"
        intro="Which AI does each job, how hard it thinks, and whether it may run right now. The factory never switches to a paid API on its own."
      />
      <SectionNotifications section="execution" />
      <ErrorBox error={act.error} />

      <Card title="Backends">
        {d.backends.length === 0 && (
          <p className="text-sm text-mute">
            No backend has been authorized on this database yet. Run <code>authorize-subscription</code> (Claude) or{" "}
            <code>authorize-codex</code> (images) once from the command line.
          </p>
        )}
        <div className="grid gap-3 md:grid-cols-2">
          {d.backends.map((b) => {
            const gate = d.gates.find((g) => g.backend === b.backend);
            return (
              <div key={b.backend} className="rounded-md border border-line bg-coal p-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium">{BACKEND_LABEL[b.backend] ?? b.backend}</span>
                  <Badge tone={b.authorized && b.enabled ? "ok" : "warn"}>
                    {!b.authorized ? "not authorized" : b.enabled ? "enabled" : "disabled"}
                  </Badge>
                </div>
                <div className="mt-1 text-xs text-mute">
                  {b.billing_class.replaceAll("_", " ")} · authorized by {b.authorized_by ?? "nobody"} {b.authorized_at && `on ${fullTime(b.authorized_at)}`}
                </div>
                {b.note && <div className="mt-1 text-xs text-mute">{b.note}</div>}
                {gate && (
                  <div className="mt-2 text-sm">
                    Usage gate:{" "}
                    <Badge tone={gate.state === "open" ? "ok" : "warn"}>
                      {gate.state === "open" ? "open" : gate.state === "suspended_until" ? `waiting until ${fullTime(gate.until)}` : "paused by a person"}
                    </Badge>
                    <div className="mt-1 text-[11px] text-mute">{gate.reason}</div>
                  </div>
                )}
                <div className="mt-3 flex flex-wrap gap-2">
                  {b.authorized && (
                    <Button
                      small
                      disabled={!operator || act.busy}
                      onClick={() =>
                        act.run(async () =>
                          e.setData(await send<Execution>("POST", `/execution/backends/${b.backend}/enabled`, { actor: operator, enabled: !b.enabled })),
                        )
                      }
                    >
                      {b.enabled ? "Disable" : "Enable"}
                    </Button>
                  )}
                  {(!gate || gate.state === "open") ? (
                    <ReasonForm
                      small
                      label="Pause this backend"
                      placeholder="Why? e.g. saving my plan limits"
                      busy={act.busy || !operator}
                      onSubmit={(r) =>
                        act.run(async () => e.setData(await send<Execution>("POST", `/execution/gates/${b.backend}`, { actor: operator, action: "suspend", reason: r })))
                      }
                    />
                  ) : (
                    <ReasonForm
                      small
                      tone="gold"
                      label="Open the gate"
                      placeholder="Why?"
                      busy={act.busy || !operator}
                      onSubmit={(r) =>
                        act.run(async () => e.setData(await send<Execution>("POST", `/execution/gates/${b.backend}`, { actor: operator, action: "open", reason: r })))
                      }
                    />
                  )}
                </div>
              </div>
            );
          })}
        </div>
        <p className="mt-3 text-xs text-mute">
          Authorizing a new backend (for example a paid API) is a separate decision made with your name on it; it is not offered here.
        </p>
      </Card>

      <Card title="How much of your Claude plan the factory may use" className="mt-4">
        <ShareEditor key={`${d.headroom.five_hour}-${d.headroom.seven_day}`} h={d.headroom} onSaved={e.setData} />
      </Card>

      <Card title="Model per job" className="mt-4">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-[11px] uppercase tracking-wider text-mute">
              <tr>
                <th className="pb-2">Job</th>
                <th className="pb-2">Backend</th>
                <th className="pb-2">Model</th>
                <th className="pb-2">Effort</th>
                <th className="pb-2">Timeout s</th>
                <th className="pb-2">Parallel</th>
                <th className="pb-2">Auto fallback</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {d.routes.map((r) => (
                <RouteEditor key={`${r.workflow}-${r.updated_at}`} r={r} onSaved={e.setData} />
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <div className="mt-4 grid gap-4 xl:grid-cols-2">
        <Card title="Calls in the last 7 days">
          {d.counts_7d.length === 0 ? (
            <p className="text-sm text-mute">No calls.</p>
          ) : (
            <table className="w-full text-sm">
              <tbody>
                {d.counts_7d.map((c) => (
                  <tr key={`${c.backend}-${c.state}`} className="border-t border-line/50">
                    <td className="py-1">{c.backend}</td>
                    <td>
                      <Badge tone={c.state === "succeeded" ? "ok" : c.state === "uncertain" || c.state === "failed" ? "bad" : "plain"}>{c.state}</Badge>
                    </td>
                    <td className="text-right text-gold">{c.count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="mt-2 text-xs text-mute">“Uncertain” means the call may have run at the provider without a confirmed result.</p>
        </Card>
        <Card title="Usage gate events">
          <ul className="space-y-1.5 text-xs text-mute">
            {d.gate_events.map((g, i) => (
              <li key={i}>
                <span className="text-text">{g.backend}</span> {g.state}
                {g.until && ` until ${fullTime(g.until)}`}: {g.reason} ({when(g.at)})
                {Object.keys(g.window_utilization).length > 0 &&
                  ` · ${Object.entries(g.window_utilization)
                    .map(([k, v]) => `${k} ${Math.round(Number(v) * 100)}%`)
                    .join(", ")}`}
              </li>
            ))}
            {d.gate_events.length === 0 && <li>None yet.</li>}
          </ul>
        </Card>
      </div>

      <Card title="Recent calls" className="mt-4">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="text-[11px] uppercase tracking-wider text-mute">
              <tr>
                <th className="pb-2">When</th>
                <th className="pb-2">Job</th>
                <th className="pb-2">Backend</th>
                <th className="pb-2">State</th>
                <th className="pb-2">Spend</th>
                <th className="pb-2">Detail</th>
              </tr>
            </thead>
            <tbody>
              {d.recent.map((o) => (
                <tr key={o.id} className="border-t border-line/50 align-top">
                  <td className="py-1 pr-2 whitespace-nowrap">{when(o.created_at)}</td>
                  <td className="pr-2">{WORKFLOW_LABEL[o.workflow] ?? o.workflow}</td>
                  <td className="pr-2">{o.backend}</td>
                  <td className="pr-2">
                    <Badge tone={o.state === "succeeded" ? "ok" : o.state === "uncertain" || o.state === "failed" ? "bad" : "plain"}>{o.state}</Badge>
                  </td>
                  <td className="pr-2">{o.actual_usd != null ? `$${Number(o.actual_usd).toFixed(2)}` : "—"}</td>
                  <td className="max-w-md truncate text-mute" title={o.detail ?? ""}>
                    {o.detail}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

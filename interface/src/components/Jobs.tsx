"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { get, send, type CreativeMode, type Job, type JobRequest, type UniverseSummary } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Badge, Button, ErrorBox, input, when } from "@/components/ui";
import { QUALITY_MODES } from "@/lib/quality";

/** What a job body may hold; the server fills in its defaults. */
export type JobBody = Partial<Omit<JobRequest, "kind" | "actor">> & { kind: JobRequest["kind"] };

export const JOB_LABEL: Record<JobRequest["kind"], string> = {
  generate: "Generate ideas",
  visualize: "Make idea visuals",
  make_art: "Make artwork",
  qualify: "Score raw ideas",
  develop: "Develop qualified ideas",
  send_to_review: "Send developed ideas to review",
  incubate_brand: "Incubate a brand",
  create_universe: "Create a universe",
  edit_asset: "Edit an image",
  adapt: "Make product files",
  versions: "Make colour versions",
  discover_topics: "Find new art topics",
  create_run: "Generation run",
  analyze: "Analyze (creative profile)",
  expand_projects: "Expand projects",
  research_equipment: "Research equipment",
  plan_ideas: "Plan manufacturing",
  studio_pass: "Studio pass",
  studio_mockup: "Studio layout mockup",
  review_art: "Art director review",
  write_slogans: "Write slogans",
  study_references: "Learn from references",
  extract_styles: "Read styles from an image",
  style_thumbnails: "Make style sample images",
  analyze_dna: "Artwork DNA analysis",
  brand_section: "Rewrite a brand section",
  board_action: "Work on a concept board",
};

export function jobLabel(kind: string) {
  return JOB_LABEL[kind as JobRequest["kind"]] ?? kind;
}

/** The app's jobs, kept fresh. One step runs at a time across the whole app. */
export function useJobs(refreshMs = 4000) {
  return useData(() => get<Job[]>("/jobs"), [], refreshMs);
}

/** Start a job as the current operator, or show why it can't start. */
export function useStartJob(onStarted?: (job: Job) => void) {
  const { operator } = useOperator();
  const act = useAction();
  const [started, setStarted] = useState<Job | null>(null);
  const start = (body: JobBody) =>
    act.run(async () => {
      const job = await send<Job>("POST", "/jobs", { actor: operator, ...body });
      setStarted(job);
      onStarted?.(job);
    });
  return { start, started, busy: act.busy, error: act.error, ready: Boolean(operator) };
}

/** A running job with its live log and a cancel button. */
export function RunningJob({ job, onChanged }: { job: Job; onChanged: () => void }) {
  const { operator } = useOperator();
  const act = useAction();
  return (
    <div className="text-sm">
      <ErrorBox error={act.error} />
      <div className="flex flex-wrap items-center gap-3">
        <Badge tone="gold">running</Badge>
        <span>
          {jobLabel(job.kind)}
          {job.count > 1 ? ` (${job.count})` : ""} · started {when(job.started_at)} by {job.actor}
        </span>
        <Button
          small
          tone="danger"
          disabled={!operator || act.busy}
          onClick={() =>
            act.run(async () => {
              await send("POST", `/jobs/${job.id}/cancel`, { actor: operator });
              onChanged();
            })
          }
        >
          Cancel
        </Button>
      </div>
      <pre className="mt-3 max-h-48 overflow-auto rounded-md border border-line bg-ink p-2 text-[11px] leading-relaxed text-mute">
        {job.log_tail.join("\n") || "Starting…"}
      </pre>
    </div>
  );
}

/** Recent finished jobs, one line each. */
export function RecentJobs({ jobs, limit = 3 }: { jobs: Job[]; limit?: number }) {
  const done = jobs.filter((j) => j.state !== "running").slice(0, limit);
  if (done.length === 0) return null;
  return (
    <ul className="mt-3 space-y-1 text-xs text-mute">
      {done.map((j) => (
        <li key={j.id}>
          <Badge tone={j.state === "finished" ? "ok" : j.state === "failed" ? "bad" : "warn"}>
            {j.state === "failed" && j.exit_code === 2 ? "stopped early" : j.state}
          </Badge>{" "}
          {jobLabel(j.kind)}
          {j.count > 1 ? ` (${j.count})` : ""} by {j.actor}, {when(j.finished_at)}
          {j.log_tail.length > 0 && <span className={j.state === "finished" ? "" : "text-bad"}> · {j.log_tail.at(-1)}</span>}
        </li>
      ))}
    </ul>
  );
}

/**
 * A small job form for a page (edit this image, make product files, new brand ...).
 * While any step runs, it shows that step instead of the form, since only one runs at a time.
 */
export function JobForm({
  children,
  submitLabel,
  body,
  disabled,
  note,
  onFinished,
}: {
  children?: ReactNode;
  submitLabel: string;
  body: () => JobBody | null;
  disabled?: boolean;
  note?: ReactNode;
  /** Called once when the started job ends, with how it ended. */
  onFinished?: (job: Job) => void;
}) {
  const jobs = useJobs(4000);
  const job = useStartJob(() => void jobs.reload());
  const running = jobs.data?.find((j) => j.state === "running");
  const mine = job.started && jobs.data?.find((j) => j.id === job.started?.id);
  const reported = useRef<string | null>(null);
  const ended = mine && mine.state !== "running" ? mine : null;
  useEffect(() => {
    if (ended && reported.current !== ended.id) {
      reported.current = ended.id;
      onFinished?.(ended);
    }
  }, [ended?.id, ended?.state]);
  if (running) {
    return (
      <div className="rounded-md border border-line p-3">
        <RunningJob job={running} onChanged={() => void jobs.reload()} />
        {running.id !== job.started?.id && (
          <p className="mt-2 text-xs text-mute">One step runs at a time. This form comes back when it ends.</p>
        )}
      </div>
    );
  }
  return (
    <form
      className="space-y-2"
      onSubmit={(e) => {
        e.preventDefault();
        const b = body();
        if (b) void job.start(b);
      }}
    >
      {children}
      <ErrorBox error={job.error} />
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" tone="gold" small disabled={!job.ready || job.busy || disabled}>
          {submitLabel}
        </Button>
        {note && <span className="text-xs text-mute">{note}</span>}
      </div>
      {mine && mine.state !== "running" && (
        <p className={mine.state === "finished" ? "text-xs text-ok" : "text-xs text-bad"}>
          {mine.state === "finished" ? "Done" : mine.state}: {mine.log_tail.at(-1) ?? ""}
        </p>
      )}
    </form>
  );
}

type Step = "generate" | "visualize" | "make_art" | "qualify" | "develop" | "send_to_review" | "incubate_brand" | "create_universe";

const STEPS: { kind: Step; hint: string; max: number; def: number; unit: string }[] = [
  { kind: "generate", hint: "New raw ideas (text only).", max: 500, def: 30, unit: "ideas" },
  { kind: "make_art", hint: "Standalone artwork in one creative mode.", max: 12, def: 4, unit: "pieces" },
  { kind: "visualize", hint: "A product visual for ideas that have none.", max: 10, def: 3, unit: "images" },
  { kind: "qualify", hint: "Score raw ideas and promote the best of each lane.", max: 500, def: 100, unit: "ideas at most" },
  { kind: "develop", hint: "Write development packets for qualified ideas.", max: 20, def: 5, unit: "ideas at most" },
  { kind: "send_to_review", hint: "Move developed ideas into your review queue (respects review capacity).", max: 20, def: 5, unit: "ideas at most" },
  { kind: "incubate_brand", hint: "One brand end to end: concept, identity, logo, images, a first collection.", max: 1, def: 1, unit: "" },
  { kind: "create_universe", hint: "An original world and cast with character reference sheets.", max: 1, def: 1, unit: "" },
];

/** The Command Center's "Run the factory" panel: every step the command line can run. */
export function RunPanel({ factoryRunning }: { factoryRunning: boolean }) {
  const jobs = useJobs(4000);
  const job = useStartJob(() => void jobs.reload());
  const modes = useData(() => get<CreativeMode[]>("/modes"), []);
  const universes = useData(() => get<UniverseSummary[]>("/universes"), []);
  const [kind, setKind] = useState<Step>("generate");
  const [count, setCount] = useState(30);
  const [mode, setMode] = useState("open_exploration");
  const [direction, setDirection] = useState("");
  const [universe, setUniverse] = useState("");
  const [characters, setCharacters] = useState(3);
  const [quality, setQuality] = useState<NonNullable<JobRequest["quality"]>>("balanced");
  const step = STEPS.find((s) => s.kind === kind)!;
  const running = jobs.data?.find((j) => j.state === "running");
  const artModes = (modes.data ?? []).filter((m) => m.kind === "artwork");
  const chosenMode = artModes.find((m) => m.name === mode);

  const choose = (k: Step) => {
    setKind(k);
    setCount(STEPS.find((s) => s.kind === k)!.def);
  };
  const submit = () => {
    const body: JobBody = { kind, count: Math.min(count, step.max) };
    if (kind === "make_art") {
      body.mode = mode;
      body.quality = quality;
      if (universe) body.universe_id = universe;
    }
    if (kind === "create_universe") body.characters = characters;
    if (["make_art", "incubate_brand", "create_universe"].includes(kind) && direction.trim()) body.direction = direction.trim();
    void job.start(body);
  };

  return (
    <div>
      <ErrorBox error={job.error} />
      {running ? (
        <RunningJob job={running} onChanged={() => void jobs.reload()} />
      ) : (
        <div className="space-y-2 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <select value={kind} onChange={(e) => choose(e.target.value as Step)} className={input} aria-label="Step">
              {STEPS.map((s) => (
                <option key={s.kind} value={s.kind}>
                  {JOB_LABEL[s.kind]}
                </option>
              ))}
            </select>
            {step.max > 1 && (
              <label className="flex items-center gap-1 text-xs text-mute">
                <input
                  type="number"
                  min={1}
                  max={step.max}
                  value={count}
                  onChange={(e) => setCount(Math.max(1, Math.min(step.max, Number(e.target.value) || 1)))}
                  className={`${input} w-20`}
                  aria-label="How many"
                />
                {step.unit} (max {step.max})
              </label>
            )}
            {kind === "make_art" && (
              <select value={mode} onChange={(e) => setMode(e.target.value)} className={input} aria-label="Creative mode">
                {artModes.map((m) => (
                  <option key={m.name} value={m.name}>
                    {m.name.replaceAll("_", " ")}
                    {m.enabled ? "" : " (off)"}
                  </option>
                ))}
              </select>
            )}
            {kind === "make_art" && (
              <select value={quality} onChange={(e) => setQuality(e.target.value as typeof quality)} className={input} aria-label="Quality mode">
                {QUALITY_MODES.map((m) => (
                  <option key={m.value} value={m.value} title={m.hint}>
                    {m.label}
                  </option>
                ))}
              </select>
            )}
            {kind === "make_art" && (universes.data?.length ?? 0) > 0 && (
              <select value={universe} onChange={(e) => setUniverse(e.target.value)} className={input} aria-label="Universe">
                <option value="">No universe</option>
                {universes.data?.map((u) => (
                  <option key={u.id} value={u.id}>
                    In {u.name}
                  </option>
                ))}
              </select>
            )}
            {kind === "create_universe" && (
              <label className="flex items-center gap-1 text-xs text-mute">
                <input
                  type="number"
                  min={2}
                  max={5}
                  value={characters}
                  onChange={(e) => setCharacters(Math.max(2, Math.min(5, Number(e.target.value) || 3)))}
                  className={`${input} w-16`}
                  aria-label="Characters"
                />
                characters
              </label>
            )}
          </div>
          {["make_art", "incubate_brand", "create_universe"].includes(kind) && (
            <input
              value={direction}
              onChange={(e) => setDirection(e.target.value)}
              maxLength={500}
              placeholder="Creative direction (optional), e.g. gym culture, bold one-color linework"
              className={`${input} w-full`}
            />
          )}
          <p className="text-xs text-mute">
            {step.hint}
            {kind === "make_art" && chosenMode && ` Mode: ${chosenMode.enabled ? chosenMode.allowance : "switched off; switch it on under Settings"}.`}
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <Button tone="gold" disabled={!job.ready || job.busy || !factoryRunning || (kind === "make_art" && (!chosenMode || !chosenMode.enabled))} onClick={submit}>
              Start
            </Button>
            <span className="text-xs text-mute">Uses your Claude and ChatGPT plan sign-ins on this computer. Never a paid API.</span>
          </div>
          {kind === "incubate_brand" && (
            <p className="text-xs text-mute">
              Results appear in the <Link href="/brands" className="text-gold hover:underline">Brand Incubator</Link>. Names are working names only: nothing is
              registered, bought or checked for trademarks.
            </p>
          )}
        </div>
      )}
      {jobs.data && <RecentJobs jobs={jobs.data} />}
    </div>
  );
}

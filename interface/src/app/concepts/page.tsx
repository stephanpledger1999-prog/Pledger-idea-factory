"use client";

import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { get, send, type Job } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Badge, Button, Card, Empty, ErrorBox, Loading, PageHeader, cx, input, when } from "@/components/ui";
import { ORIGIN_LABEL, REFINE_EXAMPLES, SUBJECT_LABEL, type BoardConcept, type BoardDetail, type BoardSummary, type Reading } from "@/lib/boards";

// One draw makes at most six pieces (the API's limit).
const MAX_DRAW = 6;

const ROWS: [keyof BoardConcept["card"], string][] = [
  ["human_experience", "Human experience"],
  ["artistic_direction", "Artistic direction"],
  ["audience_connection", "Why it reaches them"],
  ["hidden_meaning", "Hidden meaning"],
  ["typography", "Typography"],
  ["why_wear", "Why someone would wear it"],
];

function ReadingBox({ r }: { r: Reading }) {
  return (
    <div className="rounded border border-line bg-ink/50 p-2 text-[11px]" data-testid="reading">
      <p>
        <span className="text-mute">Understood: </span>
        {r.intent}
      </p>
      {r.changes.length > 0 && <p><span className="text-mute">Changed: </span>{r.changes.join("; ")}</p>}
      {r.preserve.length > 0 && <p><span className="text-mute">Kept: </span>{r.preserve.join("; ")}</p>}
      {r.lasting.length > 0 && (
        <p>
          <span className="text-mute">Remembered: </span>
          {r.lasting.map((l) => `${l.statement} (${l.scope})`).join("; ")}
        </p>
      )}
      {r.revision_only && <p className="text-mute">Only this concept: {r.revision_only}</p>}
    </div>
  );
}

function ConceptCard({
  c,
  titles,
  selected,
  onSelect,
  onState,
  onExplore,
  onRefine,
  busy,
  full,
}: {
  c: BoardConcept;
  titles: Map<string, string>;
  selected: boolean;
  onSelect: () => void;
  onState: (s: "shown" | "chosen" | "rejected") => void;
  onExplore: () => void;
  onRefine: (note: string) => void;
  busy: boolean;
  full: boolean;
}) {
  const [refining, setRefining] = useState(false);
  const [note, setNote] = useState("");
  const [subjectOpen, setSubjectOpen] = useState(false);
  const study = Object.entries(c.card.subject_study ?? {}).filter(([, v]) => v && v !== "n/a");
  const drawn = Boolean(c.artwork_id);
  const kind = c.origin.kind;
  const flags = [
    c.concept.surface_variant_of !== undefined && "a restyle of another concept",
    typeof c.concept.obvious_prop === "string" && `relies on a ${c.concept.obvious_prop}`,
  ].filter(Boolean) as string[];
  return (
    <div
      className={cx(
        "flex flex-col gap-2 rounded-lg border bg-panel p-3 text-sm",
        c.state === "chosen" ? "border-gold" : selected ? "border-gold/50" : "border-line",
      )}
      data-testid="board-concept"
    >
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="font-medium text-text">{c.card.name || c.title}</div>
          <div className="mt-0.5 flex flex-wrap gap-1 text-[11px]">
            {c.card.lens_label && <Badge>{c.card.lens_label}</Badge>}
            {c.state === "chosen" && <Badge tone="gold">chosen</Badge>}
            {drawn && <Badge tone="ok">drawn</Badge>}
            {kind && (
              <span className="text-mute">
                {ORIGIN_LABEL[kind] ?? kind} {(c.origin.from ?? []).map((id) => `“${titles.get(id) ?? "a concept"}”`).join(" + ")}
              </span>
            )}
          </div>
        </div>
        <div className="text-right text-xs">
          {c.score !== null && <div className="text-gold" title="The art director's score for the concept (0 to 10), before anything is drawn">{c.score.toFixed(1)}</div>}
          {!drawn && (
            <label className="mt-1 flex items-center gap-1 text-mute" title="Select to combine">
              <input type="checkbox" checked={selected} onChange={onSelect} aria-label={`Select ${c.title}`} />
              select
            </label>
          )}
        </div>
      </div>
      <p className="text-text/90">{c.card.visual}</p>
      <dl className="space-y-1 text-xs">
        {ROWS.map(([k, label]) =>
          c.card[k] ? (
            <div key={k}>
              <dt className="inline text-mute">{label}: </dt>
              <dd className="inline">{String(c.card[k])}</dd>
            </div>
          ) : null,
        )}
      </dl>
      {study.length > 0 && (
        <div className="text-xs">
          <button type="button" className="text-gold hover:underline" onClick={() => setSubjectOpen(!subjectOpen)} aria-expanded={subjectOpen}>
            {subjectOpen ? "▾" : "▸"} The subject
          </button>
          {subjectOpen && (
            <dl className="mt-1 space-y-0.5">
              {study.map(([k, v]) => (
                <div key={k}>
                  <dt className="inline text-mute">{SUBJECT_LABEL[k] ?? k}: </dt>
                  <dd className="inline">{v}</dd>
                </div>
              ))}
            </dl>
          )}
        </div>
      )}
      {flags.length > 0 && <p className="text-[11px] text-warn">Marked down: {flags.join("; ")}.</p>}
      {c.origin.reading && <ReadingBox r={c.origin.reading} />}
      {drawn ? (
        <Link href={`/artwork?id=${c.artwork_id}`} className="text-xs text-gold hover:underline">
          See “{c.artwork_title ?? "the artwork"}”
        </Link>
      ) : (
        <div className="mt-auto space-y-2">
          <div className="flex flex-wrap gap-2">
            {c.state === "chosen" ? (
              <Button onClick={() => onState("shown")} disabled={busy}>Unchoose</Button>
            ) : (
              <Button tone="gold" onClick={() => onState("chosen")} disabled={busy || full} title={full ? "Six are chosen: draw them, or unchoose one" : undefined}>
                Choose
              </Button>
            )}
            <Button onClick={onExplore} disabled={busy} title="Four fundamentally different interpretations of this one">
              Explore further
            </Button>
            <Button onClick={() => setRefining(!refining)} disabled={busy}>Refine</Button>
            {c.state !== "chosen" && (
              <Button onClick={() => onState("rejected")} disabled={busy}>Reject</Button>
            )}
          </div>
          {refining && (
            <div className="space-y-1">
              <textarea
                value={note}
                onChange={(e) => setNote(e.target.value)}
                rows={2}
                maxLength={800}
                placeholder="Say what to change, in your own words"
                className={`${input} w-full text-xs`}
                aria-label="What to change"
              />
              <div className="flex flex-wrap gap-1">
                {REFINE_EXAMPLES.map((ex) => (
                  <button key={ex} type="button" className="rounded border border-line px-1.5 py-0.5 text-[11px] text-mute hover:border-gold/60 hover:text-text" onClick={() => setNote(ex)}>
                    {ex}
                  </button>
                ))}
              </div>
              <Button
                tone="gold"
                disabled={busy || note.trim().length < 3}
                onClick={() => {
                  onRefine(note.trim());
                  setRefining(false);
                  setNote("");
                }}
              >
                Refine this concept
              </Button>
              <p className="text-[11px] text-mute">Only what you ask for changes. If it sounds like a lasting taste, it is remembered for later work too, and you can forget it below.</p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function Board({ id }: { id: string }) {
  const { operator } = useOperator();
  const [job, setJob] = useState<string | null>(null);
  const [jobNote, setJobNote] = useState<string | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [moreOpen, setMoreOpen] = useState(false);
  const act = useAction();
  // Poll while a job writes concepts or a draw run is still making the chosen ones.
  const [drawing, setDrawing] = useState(false);
  const data = useData(() => get<BoardDetail>(`/concept-boards/${id}`), [id, job, drawing], job || drawing ? 4000 : 0);
  useEffect(() => {
    setDrawing((data.data?.draw_runs ?? []).some((r) => r.status === "queued" || r.status === "running"));
  }, [data.data]);
  const jobs = useData(() => (job ? get<Job[]>("/jobs") : Promise.resolve([] as Job[])), [job], job ? 3000 : 0);
  useEffect(() => {
    const j = jobs.data?.find((x) => x.id === job);
    if (!j || j.state === "running") return;
    if (j.state !== "finished") setJobNote(`That did not finish (${j.state}). ${j.log_tail.slice(-2).join(" ")}`);
    setJob(null);
    data.reload();
  }, [jobs.data]);

  if (data.loading && !data.data) return <Loading />;
  if (!data.data) return <ErrorBox error={data.error} />;
  const { board, concepts, remembered, draw_runs } = data.data;
  const titles = new Map(concepts.map((c) => [c.id, c.card.name || c.title]));
  const onBoard = concepts.filter((c) => c.state === "shown" || c.state === "chosen" || c.artwork_id);
  const more = concepts.filter((c) => c.state === "more" && !c.artwork_id);
  const rejected = concepts.filter((c) => c.state === "rejected" && !c.artwork_id);
  const toDraw = concepts.filter((c) => c.state === "chosen" && !c.artwork_id);
  const full = toDraw.length >= MAX_DRAW;
  const busy = act.busy || job !== null;

  const setState = (cid: string, state: "shown" | "chosen" | "rejected") =>
    act.run(async () => {
      await send("POST", `/concept-boards/${id}/concepts/${cid}/state`, { actor: operator, state });
      data.reload();
    });
  const doAct = (action: "explore" | "combine" | "refine", ids: string[], note = "") =>
    act.run(async () => {
      setJobNote(null);
      const r = await send<{ job: Job }>("POST", `/concept-boards/${id}/act`, { actor: operator, action, concept_ids: ids, note });
      setJob(r.job.id);
      setSelected([]);
    });
  const draw = () =>
    act.run(async () => {
      await send("POST", `/concept-boards/${id}/draw`, { actor: operator, concept_ids: toDraw.slice(0, MAX_DRAW).map((c) => c.id) });
      setDrawing(true);
      data.reload();
    });
  const forget = (pid: string) =>
    act.run(async () => {
      await send("POST", `/creative/remembered/${pid}/forget`, { actor: operator });
      data.reload();
    });
  const card = (c: BoardConcept) => (
    <ConceptCard
      key={c.id}
      c={c}
      titles={titles}
      busy={busy}
      full={full}
      selected={selected.includes(c.id)}
      onSelect={() => setSelected((s) => (s.includes(c.id) ? s.filter((x) => x !== c.id) : [...s, c.id].slice(-4)))}
      onState={(s) => void setState(c.id, s)}
      onExplore={() => void doAct("explore", [c.id])}
      onRefine={(note) => void doAct("refine", [c.id], note)}
    />
  );

  return (
    <div className="space-y-4">
      <Card
        title={board.title}
        right={
          <span className="text-xs text-mute">
            {board.brand ? `${board.brand} · ` : ""}
            {when(board.created_at)}
          </span>
        }
      >
        <div className="space-y-2 text-sm">
          <p className="text-mute">
            Nothing is drawn until you choose. Choose the concepts you want, refine one in your own words, explore one further, or select two to four and combine them. Then draw the ones you chose.
          </p>
          {(board.study.experiences ?? []).length > 0 && (
            <p className="text-xs">
              <span className="text-mute">Human experiences explored: </span>
              {(board.study.experiences ?? []).join(" · ")}
            </p>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <Button tone="gold" disabled={busy || toDraw.length === 0} onClick={() => void draw()}>
              {toDraw.length ? `Draw ${toDraw.length} chosen` : "Choose concepts to draw"}
            </Button>
            <Button disabled={busy || selected.length < 2} onClick={() => void doAct("combine", selected)}>
              Combine {selected.length >= 2 ? selected.length : ""} selected
            </Button>
            {job && <Badge tone="gold">writing and judging new concepts…</Badge>}
            {drawing && <Badge tone="gold">drawing…</Badge>}
            {full && <span className="text-xs text-mute">Six chosen: one draw makes up to six.</span>}
          </div>
          {jobNote && <p className="text-xs text-warn">{jobNote}</p>}
          <ErrorBox error={act.error} />
          {draw_runs.length > 0 && (
            <p className="text-xs">
              <span className="text-mute">Drawing: </span>
              {draw_runs.map((r) => (
                <Link key={r.id} href={`/generate?run=${r.id}`} className="mr-2 text-gold hover:underline">
                  run {when(r.created_at)} ({r.status})
                </Link>
              ))}
            </p>
          )}
        </div>
      </Card>

      <div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3" data-testid="board-grid">
        {onBoard.map(card)}
      </div>

      {more.length > 0 && (
        <Card title={`More concepts (${more.length})`} right={<button type="button" className="text-xs text-gold hover:underline" onClick={() => setMoreOpen(!moreOpen)}>{moreOpen ? "Hide" : "Show"}</button>}>
          {moreOpen ? (
            <div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">{more.map(card)}</div>
          ) : (
            <p className="text-xs text-mute">The other candidates the art director ranked lower, and originals you refined. Any of them can still be chosen.</p>
          )}
        </Card>
      )}

      {rejected.length > 0 && (
        <p className="text-xs text-mute">
          Rejected:{" "}
          {rejected.map((c) => (
            <button key={c.id} type="button" className="mr-2 hover:text-text" onClick={() => void setState(c.id, "shown")} title="Put back on the board">
              “{c.card.name || c.title}” ↺
            </button>
          ))}
        </p>
      )}

      <Card title="What the factory remembers here">
        {remembered.length === 0 ? (
          <p className="text-xs text-mute">Nothing yet. When you refine a concept with a lasting taste (“less fantasy”, “something women relate to”), it is kept here and steers later concepts for this brand, project or audience.</p>
        ) : (
          <ul className="space-y-1 text-xs" data-testid="remembered">
            {remembered.map((p) => (
              <li key={p.id} className="flex items-start justify-between gap-2">
                <span>
                  {p.statement} <span className="text-mute">({p.scope}{p.source_text ? `, from “${p.source_text}”` : ""})</span>
                </span>
                <button type="button" className="text-mute hover:text-bad" onClick={() => void forget(p.id)}>
                  Forget
                </button>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

function Page() {
  const params = useSearchParams();
  const id = params.get("id");
  const list = useData(() => get<{ boards: BoardSummary[] }>("/concept-boards"), []);
  return (
    <div>
      <PageHeader
        title="Concept boards"
        intro="Concepts to choose from before anything is drawn. Turn on “Show me concepts first” when you create artwork to get one."
      />
      {id ? (
        <Board id={id} />
      ) : list.loading ? (
        <Loading />
      ) : (list.data?.boards.length ?? 0) === 0 ? (
        <Empty>
          No concept board yet. On <Link href="/create" className="text-gold hover:underline">Create</Link>, turn on “Show me concepts first”.
        </Empty>
      ) : (
        <div className="grid max-w-4xl gap-2">
          {list.data!.boards.map((b) => (
            <Link key={b.id} href={`/concepts?id=${b.id}`} className="rounded-lg border border-line bg-panel p-3 text-sm hover:border-gold/60">
              <div className="text-text">{b.title}</div>
              <div className="text-xs text-mute">
                {b.brand ? `${b.brand} · ` : ""}
                {b.total} concepts · {b.chosen} chosen · {b.drawn} drawn · {when(b.created_at)}
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}

export default function ConceptsPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Page />
    </Suspense>
  );
}

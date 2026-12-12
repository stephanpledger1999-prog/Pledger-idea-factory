"use client";

/** Edit part of an artwork (ADR 0026): paint or lasso an area, say what should change,
 *  and the result comes back as a proposed version to compare and accept or discard.
 *  Only the selected pixels can change: the server composites the edit through the mask. */

import { useEffect, useRef, useState } from "react";
import { assetUrl, send, type Job } from "@/lib/api";
import { useAction, useOperator } from "@/lib/hooks";
import { Badge, Button, Card, ErrorBox, cx, input } from "@/components/ui";
import { RunningJob, useJobs } from "@/components/Jobs";
import { StyleStudio } from "@/components/StyleStudio";
import { EMPTY_BLEND, isEmpty, type Blend } from "@/lib/visualStyles";
import { HOW_LABEL, type AreaPreview, type Design, type How, type Version } from "@/lib/studio";

type Tool = "brush" | "lasso" | "erase";
const PAINT = "rgb(255,0,200)";
const MAX_HISTORY = 40;

const TOOL_LABEL: Record<Tool, string> = { brush: "Select area: brush", lasso: "Select area: lasso", erase: "Erase selection" };

function howTone(h: How) {
  return h === "direct" ? "ok" : h === "local" ? "gold" : h === "prompt" ? "plain" : "bad";
}

/** Before and after, one over the other, with a slider. */
export function BeforeAfter({ before, after }: { before: string; after: string }) {
  const [pos, setPos] = useState(50);
  return (
    <div>
      <div className="relative overflow-hidden rounded-md">
        <img src={assetUrl(before)} alt="before" className="art-surface block w-full object-contain" />
        <div className="absolute inset-0" style={{ clipPath: `inset(0 0 0 ${pos}%)` }}>
          <img src={assetUrl(after)} alt="after" className="art-surface block w-full object-contain" />
        </div>
        <div className="pointer-events-none absolute inset-y-0 w-0.5 bg-gold" style={{ left: `${pos}%` }} />
        <span className="absolute left-2 top-2 rounded bg-ink/80 px-1.5 text-[11px]">Before</span>
        <span className="absolute right-2 top-2 rounded bg-ink/80 px-1.5 text-[11px]">After</span>
      </div>
      <input aria-label="Compare before and after" type="range" min={0} max={100} value={pos} onChange={(e) => setPos(Number(e.target.value))} className="mt-2 w-full accent-[#c9a227]" />
    </div>
  );
}

export function AreaEditor({
  design,
  version,
  onChanged,
  reload,
  onNext,
}: {
  design: Design;
  version: Version;
  onChanged: (d: Design) => void;
  reload: () => void;
  onNext: () => void;
}) {
  const { operator } = useOperator();
  const act = useAction();
  const imgRef = useRef<HTMLImageElement>(null);
  const maskRef = useRef<HTMLCanvasElement>(null);
  const [size, setSize] = useState<{ w: number; h: number } | null>(null);
  const [tool, setTool] = useState<Tool>("brush");
  const [brush, setBrush] = useState(6); // % of the shorter side
  const [share, setShare] = useState(0);
  const [lasso, setLasso] = useState<{ x: number; y: number }[] | null>(null);
  const drawing = useRef<{ last: { x: number; y: number } | null } | null>(null);
  const history = useRef<ImageData[]>([]);
  const future = useRef<ImageData[]>([]);
  const [, bump] = useState(0);
  const [change, setChange] = useState("");
  const [keep, setKeep] = useState("");
  const [avoid, setAvoid] = useState("");
  // Restyle only the selected area (Visual Style Studio), e.g. the lettering as engraving.
  const [styles, setStyles] = useState<Blend>(EMPTY_BLEND);
  const [preview, setPreview] = useState<AreaPreview | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [myJob, setMyJob] = useState<string | null>(null);
  const jobs = useJobs(3000);
  const running = jobs.data?.find((j) => j.state === "running");
  const ended = myJob ? jobs.data?.find((j) => j.id === myJob && j.state !== "running") : undefined;

  useEffect(() => {
    if (!ended) return;
    setMyJob(null);
    reload();
  }, [ended?.id]);

  // A new version clears the selection (it was drawn on the old picture).
  useEffect(() => {
    setSize(null);
    setShare(0);
    setPreview(null);
    history.current = [];
    future.current = [];
  }, [version.id]);

  const proposals = design.versions.filter((v) => v.state === "proposed" && v.parent_version_id === version.id);
  const proposal = proposals.at(-1) ?? null;
  const lastDecided = [...design.versions]
    .filter((v) => v.action === "area_edit" && v.state !== "proposed" && v.decided_at)
    .sort((a, b) => (a.decided_at! < b.decided_at! ? 1 : -1))[0];
  const editRunning = design.passes.some((p) => p.action === "area_edit" && p.status === "running") || Boolean(myJob);

  const ctx = () => maskRef.current?.getContext("2d", { willReadFrequently: true }) ?? null;
  const measure = () => {
    const c = ctx();
    if (!c || !size) return;
    const data = c.getImageData(0, 0, size.w, size.h).data;
    let n = 0;
    for (let i = 3; i < data.length; i += 16) if ((data[i] ?? 0) > 0) n++; // every 4th pixel
    setShare(n / (data.length / 16));
  };
  const snapshot = () => {
    const c = ctx();
    if (!c || !size) return;
    history.current = [...history.current.slice(-MAX_HISTORY + 1), c.getImageData(0, 0, size.w, size.h)];
    future.current = [];
    bump((n) => n + 1);
  };
  const restore = (img: ImageData | null) => {
    const c = ctx();
    if (!c || !size) return;
    c.clearRect(0, 0, size.w, size.h);
    if (img) c.putImageData(img, 0, 0);
    measure();
    setPreview(null);
    bump((n) => n + 1);
  };
  const undo = () => {
    const c = ctx();
    if (!c || !size || history.current.length === 0) return;
    future.current = [c.getImageData(0, 0, size.w, size.h), ...future.current];
    const prev = history.current.pop()!;
    restore(prev);
  };
  const redo = () => {
    const c = ctx();
    if (!c || !size || future.current.length === 0) return;
    history.current = [...history.current, c.getImageData(0, 0, size.w, size.h)];
    const [next, ...rest] = future.current;
    future.current = rest;
    restore(next ?? null);
  };
  const reset = () => {
    snapshot();
    restore(null);
  };

  const point = (e: React.PointerEvent) => {
    const el = maskRef.current!;
    const r = el.getBoundingClientRect();
    return { x: ((e.clientX - r.left) / r.width) * size!.w, y: ((e.clientY - r.top) / r.height) * size!.h };
  };
  const radius = () => (Math.min(size!.w, size!.h) * brush) / 200;
  const stroke = (a: { x: number; y: number }, b: { x: number; y: number }) => {
    const c = ctx();
    if (!c) return;
    c.globalCompositeOperation = tool === "erase" ? "destination-out" : "source-over";
    c.strokeStyle = PAINT;
    c.fillStyle = PAINT;
    c.lineCap = "round";
    c.lineJoin = "round";
    c.lineWidth = radius() * 2;
    c.beginPath();
    c.moveTo(a.x, a.y);
    c.lineTo(b.x, b.y);
    c.stroke();
    c.beginPath();
    c.arc(b.x, b.y, radius(), 0, Math.PI * 2);
    c.fill();
  };
  const down = (e: React.PointerEvent) => {
    if (!size) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    snapshot();
    const p = point(e);
    if (tool === "lasso") {
      setLasso([p]);
    } else {
      drawing.current = { last: p };
      stroke(p, p);
    }
  };
  const move = (e: React.PointerEvent) => {
    if (!size) return;
    const p = point(e);
    if (tool === "lasso" && lasso) {
      const last = lasso[lasso.length - 1];
      if (!last || Math.hypot(p.x - last.x, p.y - last.y) > 2) setLasso([...lasso, p]);
    } else if (drawing.current?.last) {
      stroke(drawing.current.last, p);
      drawing.current.last = p;
    }
  };
  const up = () => {
    if (tool === "lasso" && lasso && lasso.length > 2) {
      const c = ctx();
      if (c) {
        c.globalCompositeOperation = "source-over";
        c.fillStyle = PAINT;
        c.beginPath();
        c.moveTo(lasso[0]!.x, lasso[0]!.y);
        for (const p of lasso.slice(1)) c.lineTo(p.x, p.y);
        c.closePath();
        c.fill();
      }
    }
    setLasso(null);
    drawing.current = null;
    measure();
    setPreview(null);
  };

  const maskPng = () => maskRef.current!.toDataURL("image/png");
  const restyling = !isEmpty(styles);
  const spec = () => ({ version_id: version.id, mask_png: maskPng(), change, keep, avoid, ...(restyling ? { styles } : {}) });
  const showInstruction = () =>
    act.run(async () => setPreview(await send<AreaPreview>("POST", `/studio/designs/${design.id}/area-edit/preview`, spec())));
  const makeEdit = () =>
    act.run(async () => {
      const r = await send<{ job: Job | null; message: string }>("POST", `/studio/designs/${design.id}/area-edit`, { actor: operator, ...spec() });
      setMessage(r.message);
      if (r.job) setMyJob(r.job.id);
      void jobs.reload();
      reload();
    });
  const decide = (v: Version, decision: "accept" | "discard" | "undo") =>
    act.run(async () => onChanged(await send<Design>("POST", `/studio/designs/${design.id}/versions/${v.id}/decide`, { actor: operator, decision })));

  const ready = share > 0 && (change.trim().length > 0 || restyling);
  const nextStep = !ready ? (share === 0 ? "Paint over the part to change, or draw around it with the lasso." : "Say what should change in the selected area, or restyle it.") : null;

  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
      <Card
        title={`Edit part of v${version.number}`}
        right={
          <div className="flex flex-wrap items-center gap-1">
            <Button small tone="ghost" disabled={history.current.length === 0} onClick={undo} title="Undo the last stroke">
              Undo
            </Button>
            <Button small tone="ghost" disabled={future.current.length === 0} onClick={redo} title="Redo">
              Redo
            </Button>
            <Button small tone="ghost" disabled={share === 0} onClick={reset} title="Clear the whole selection">
              Reset
            </Button>
          </div>
        }
      >
        <div className="mb-2 flex flex-wrap items-center gap-1" role="toolbar" aria-label="Selection tools">
          {(["brush", "lasso", "erase"] as const).map((t) => (
            <button
              key={t}
              onClick={() => setTool(t)}
              aria-pressed={tool === t}
              className={cx("rounded-md border px-2.5 py-1.5 text-xs font-semibold", tool === t ? "border-gold bg-coal text-gold" : "border-line hover:border-gold/60")}
            >
              {TOOL_LABEL[t]}
            </button>
          ))}
          {tool !== "lasso" && (
            <label className="ml-2 flex items-center gap-2 text-xs text-mute">
              Brush size
              <input type="range" min={1} max={20} value={brush} onChange={(e) => setBrush(Number(e.target.value))} className="w-28 accent-[#c9a227]" />
            </label>
          )}
          <span className="ml-auto text-xs text-mute" data-testid="selection-share">
            {share > 0 ? `${Math.max(1, Math.round(share * 100))}% of the image selected` : "Nothing selected yet"}
          </span>
        </div>
        <div className="relative mx-auto select-none" style={{ touchAction: "none", maxWidth: size ? `min(100%, ${(70 * size.w) / size.h}vh)` : undefined }}>
          <img
            ref={imgRef}
            src={assetUrl(version.image)}
            alt={version.title}
            className="art-surface block w-full rounded-md object-contain"
            onLoad={(e) => setSize({ w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight })}
            draggable={false}
          />
          {size && (
            <>
              <canvas
                ref={maskRef}
                width={size.w}
                height={size.h}
                data-testid="selection-canvas"
                className={cx("absolute inset-0 h-full w-full opacity-45", tool === "lasso" ? "cursor-crosshair" : "cursor-cell")}
                onPointerDown={down}
                onPointerMove={move}
                onPointerUp={up}
                onPointerCancel={up}
              />
              {lasso && (
                <svg className="pointer-events-none absolute inset-0 h-full w-full" viewBox={`0 0 ${size.w} ${size.h}`} preserveAspectRatio="none">
                  <polyline points={lasso.map((p) => `${p.x},${p.y}`).join(" ")} fill="rgba(255,0,200,0.15)" stroke={PAINT} strokeWidth={Math.max(2, size.w / 300)} strokeDasharray="8 6" />
                </svg>
              )}
            </>
          )}
        </div>
        <p className="mt-2 text-xs text-mute">
          The selected area shows in pink. Only the selected pixels can change; everything else is copied from this version unchanged.
        </p>
      </Card>

      <div className="space-y-3">
        <Card title="What should change here?">
          <textarea
            className={cx(input, "w-full")}
            rows={3}
            value={change}
            placeholder="e.g. hand-lettered brush script, bone white, same size and position"
            onChange={(e) => {
              setChange(e.target.value);
              setPreview(null);
            }}
            aria-label="What should change here?"
          />
          <div className="mt-2">
            <StyleStudio
              testId="area-styles"
              title="Restyle this area"
              value={styles}
              onChange={(b) => {
                setStyles(b);
                setPreview(null);
              }}
            />
          </div>
          <details className="mt-2 text-xs">
            <summary className="cursor-pointer text-mute hover:text-gold">More options</summary>
            <label className="mt-2 block text-mute">
              Keep exactly (optional)
              <textarea className={cx(input, "mt-1 w-full")} rows={2} value={keep} placeholder="e.g. the lifter, bowed barbell and chalk cloud" onChange={(e) => { setKeep(e.target.value); setPreview(null); }} />
            </label>
            <label className="mt-2 block text-mute">
              Avoid (optional)
              <input className={cx(input, "mt-1 w-full")} value={avoid} onChange={(e) => { setAvoid(e.target.value); setPreview(null); }} />
            </label>
            <Button small tone="ghost" disabled={!ready || act.busy} onClick={showInstruction}>
              Show the instruction
            </Button>
            {preview && (
              <div className="mt-2 space-y-2">
                <pre className="whitespace-pre-wrap rounded border border-line bg-ink p-2 text-[11px] leading-relaxed" data-testid="area-instruction">{preview.prompts[0]}</pre>
                <p className="text-mute">{preview.note}</p>
                <table className="w-full text-[11px]">
                  <tbody>
                    {Object.entries(preview.capabilities).map(([k, c]) => (
                      <tr key={k} className="border-t border-line align-top">
                        <td className="py-1 pr-2">{c.label}</td>
                        <td className="py-1 pr-2">
                          <Badge tone={howTone(c.how)}>{HOW_LABEL[c.how]}</Badge>
                        </td>
                        <td className="py-1 text-mute">{c.note}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </details>
          <ErrorBox error={act.error} />
          {nextStep && <p className="mt-2 text-xs text-mute">{nextStep}</p>}
          <div className="mt-3">
            {running && running.id !== myJob ? (
              <RunningJob job={running} onChanged={() => void jobs.reload()} />
            ) : (
              <Button tone="gold" disabled={!operator || !ready || act.busy || editRunning || Boolean(proposal)} onClick={makeEdit} title={proposal ? "Accept or discard the proposed edit first" : "One image call on your ChatGPT plan"}>
                {editRunning ? "Making the edit…" : "Make the edit"}
              </Button>
            )}
          </div>
          {message && <p className="mt-2 text-xs text-mute">{message}</p>}
        </Card>

        {proposal && (
          <Card title="Proposed edit">
            <BeforeAfter before={version.image} after={proposal.image} />
            <p className="mt-2 text-xs text-mute">
              {proposal.checks.outside_unchanged ? "Checked: every pixel outside the selection is unchanged." : `Warning: ${proposal.checks.outside_changed_pixels ?? "some"} pixels outside the selection differ.`}
              {proposal.status === "quarantined" && " Held by an exclusion."}
            </p>
            <div className="mt-2 flex flex-wrap gap-2">
              <Button tone="gold" disabled={!operator || act.busy || proposal.status === "quarantined"} onClick={() => void decide(proposal, "accept")}>
                Accept as v{proposal.number}
              </Button>
              <Button tone="ghost" disabled={!operator || act.busy} onClick={() => void decide(proposal, "discard")}>
                Discard
              </Button>
            </div>
            <p className="mt-2 text-[11px] text-mute">Not right? Discard it, adjust the selection or the wording, and make the edit again.</p>
          </Card>
        )}

        {lastDecided && !proposal && (
          <Card>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span>
                Last edit v{lastDecided.number} {lastDecided.state === "accepted" ? "accepted" : "discarded"} by {lastDecided.decided_by}.
              </span>
              <Button small tone="ghost" disabled={!operator || act.busy} onClick={() => void decide(lastDecided, "undo")}>
                Undo
              </Button>
            </div>
          </Card>
        )}

        <Button tone={proposal ? "plain" : "gold"} disabled={Boolean(proposal)} onClick={onNext}>
          Next: place on product →
        </Button>
      </div>
    </div>
  );
}

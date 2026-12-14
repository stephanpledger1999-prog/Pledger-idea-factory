"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { assetUrl, get, send } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import type { Member, Workspace } from "@/lib/brandStudio";
import { Badge, Button, Card, ErrorBox, cx, input } from "@/components/ui";

type Kinds = { kinds: Record<string, { label: string; help: string }>; keep: Record<string, string> };
type Prepared = {
  design_id: string;
  design_created: boolean;
  pass: Record<string, unknown>;
  preview: { prompts: string[]; count: number; backend_label: string };
  keep: { key: string; label: string; locked: boolean }[];
  explore: string;
  logo: { asset: string; name: string; version: number } | null;
  references_used: { title: string; role: string; strength: number; why: string }[];
  chosen: string[];
  studio_link: string;
};

/** Develop one piece for the brand: choose a step, review Keep and Explore, then start. */
export function DevelopPanel({ w, piece, onClose }: { w: Workspace; piece: Member; onClose: () => void }) {
  const { operator } = useOperator();
  const router = useRouter();
  const kinds = useData(() => get<Kinds>("/brand-studio-develop-kinds"), []);
  // The saved picks for this piece, so the selector shows (and edits) what a run would use.
  const saved = useData(() => get<{ chosen: string[] }>(`/brand-studio/${w.id}/picks?artwork_id=${piece.artwork_id}`), [w.id, piece.artwork_id]);
  const { busy, error, run } = useAction();
  const [kind, setKind] = useState("next_scene");
  const [explore, setExplore] = useState("");
  const [unlock, setUnlock] = useState<string[]>([]);
  const [count, setCount] = useState(2);
  const [prep, setPrep] = useState<Prepared | null>(null);
  // null: keep this piece's earlier picks; a list (even empty) replaces them.
  const [picked, setPicked] = useState<string[] | null>(null);
  const sources = w.members.filter((m) => m.artwork_id && m.artwork_id !== piece.artwork_id && m.role !== "excluded");
  const current = picked ?? saved.data?.chosen ?? [];
  const togglePick = (id: string) => {
    const cur = current;
    setPrep(null);
    setPicked(cur.includes(id) ? cur.filter((x) => x !== id) : cur.length < 4 ? [...cur, id] : cur);
  };
  const [started, setStarted] = useState<string | null>(null);
  const review = () =>
    run(async () => {
      setStarted(null);
      const p = await send<Prepared>("POST", `/brand-studio/${w.id}/develop`, { actor: operator, artwork_id: piece.artwork_id, kind, explore, unlock, count, ...(picked === null ? {} : { references: picked }) });
      setPrep(p);
      setPicked(p.chosen);
    });
  const start = () =>
    prep &&
    run(async () => {
      const r = await send<{ message: string }>("POST", `/studio/designs/${prep.design_id}/passes`, { actor: operator, ...prep.pass });
      setStarted(r.message);
    });
  const k = kinds.data;
  return (
    <Card title={`Develop “${piece.title}” for ${w.name}`} right={<Button small tone="ghost" onClick={onClose}>Close</Button>} className="mt-4">
      <div className="grid gap-4 lg:grid-cols-[200px_1fr]" data-testid="develop-panel">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        {piece.image ? <img src={assetUrl(piece.image)} alt="" className="art-surface h-56 w-full rounded object-contain" /> : <div className="art-surface h-56 rounded" />}
        <div className="space-y-3 text-sm">
          <div className="flex flex-wrap gap-1">
            {k &&
              Object.entries(k.kinds).map(([key, v]) => (
                <button key={key} type="button" title={v.help} onClick={() => (setKind(key), setPrep(null))} className={cx("rounded-md border px-3 py-1", kind === key ? "border-gold text-gold" : "border-line")}>
                  {v.label}
                </button>
              ))}
            <button
              type="button"
              disabled={busy || !operator}
              title="Opens this piece's brand design in the Studio, so the edit stays in the brand"
              onClick={() =>
                void run(async () => {
                  const d = await send<{ design_id: string }>("POST", `/brand-studio/${w.id}/design`, { actor: operator, artwork_id: piece.artwork_id });
                  router.push(`/studio?design=${d.design_id}&step=edit`);
                })
              }
              className="rounded-md border border-line px-3 py-1 hover:border-gold/60"
            >
              Edit selected area
            </button>
          </div>
          {k && <p className="text-xs text-mute">{k.kinds[kind]?.help}</p>}
          <div className="grid gap-3 md:grid-cols-2">
            <div>
              <div className="text-[11px] uppercase tracking-[0.14em] text-gold">Keep (locked)</div>
              <ul className="mt-1 space-y-1" data-testid="develop-keep">
                {k &&
                  Object.entries(k.keep).map(([key, label]) => (
                    <li key={key}>
                      <label className="flex items-center gap-2">
                        <input type="checkbox" checked={!unlock.includes(key)} onChange={(e) => (setPrep(null), setUnlock(e.target.checked ? unlock.filter((x) => x !== key) : [...unlock, key]))} />
                        {label}
                      </label>
                    </li>
                  ))}
              </ul>
            </div>
            <div>
              <div className="text-[11px] uppercase tracking-[0.14em] text-gold">Explore</div>
              <textarea className={cx(input, "mt-1 min-h-24 w-full")} value={explore} onChange={(e) => (setPrep(null), setExplore(e.target.value))} placeholder="What should change? e.g. the grip comes back, knee driving forward" aria-label="Explore" />
              {kind === "variations" && (
                <label className="mt-1 flex items-center gap-2 text-xs">
                  How many
                  <select className={input} value={count} onChange={(e) => setCount(Number(e.target.value))}>
                    {[1, 2, 3, 4].map((n) => (
                      <option key={n}>{n}</option>
                    ))}
                  </select>
                </label>
              )}
            </div>
          </div>
          {sources.length > 0 && (
            <details data-testid="develop-sources">
              <summary className="cursor-pointer text-xs text-mute">
                Use specific references {current.length ? `(${current.length} chosen)` : "(optional: otherwise the brand's memory picks one per purpose)"}
              </summary>
              <p className="mt-1 text-xs text-mute">Pick up to 4 of this brand&apos;s pieces, for example a pose and the stone texture a brief names. They go first; brand memory fills any seat left.</p>
              <div className="mt-2 flex flex-wrap gap-2">
                {sources.map((m) => {
                  const on = current.includes(m.artwork_id as string);
                  return (
                    <button key={m.member_id} type="button" onClick={() => togglePick(m.artwork_id as string)} title={`${m.title} (${m.role})`} className={cx("w-20 rounded border p-1 text-left text-[10px]", on ? "border-gold" : "border-line opacity-70")} aria-pressed={on}>
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      {m.image ? <img src={assetUrl(m.image)} alt="" className="art-surface h-14 w-full rounded object-contain" /> : <div className="art-surface h-14 rounded" />}
                      <span className="line-clamp-2">{m.title}</span>
                    </button>
                  );
                })}
              </div>
              {current.length > 0 && (
                <button type="button" className="mt-1 text-xs underline" onClick={() => (setPrep(null), setPicked([]))}>
                  Clear the picks
                </button>
              )}
            </details>
          )}
          <Button tone="gold" disabled={busy || !operator} onClick={review}>
            Review the changes
          </Button>
          <ErrorBox error={error} />
          {prep && (
            <div className="space-y-2 rounded-md border border-gold/40 p-3" data-testid="develop-review">
              <div className="flex flex-wrap gap-1">
                {prep.keep.map((x) => (
                  <Badge key={x.key} tone={x.locked ? "gold" : "plain"}>
                    {x.locked ? "Keep" : "Unlocked"}: {x.label}
                  </Badge>
                ))}
              </div>
              <p>
                <b>Explore:</b> {prep.explore || "(nothing named)"}
              </p>
              <p className="text-xs">
                <b>Logo:</b> {prep.logo ? `${prep.logo.name}, official version ${prep.logo.version}, added afterwards as its own layer, never redrawn` : "none (unlocked)"}
              </p>
              <p className="text-xs">
                <b>References this run will use:</b>{" "}
                {prep.references_used.length ? prep.references_used.map((r) => `${r.title} (${r.role}, ${r.strength}%${r.why.startsWith("chosen") ? ", chosen by you" : ""})`).join("; ") : "the piece only"}
              </p>
              <details>
                <summary className="cursor-pointer text-xs text-mute">The exact instruction ({prep.preview.backend_label})</summary>
                <pre className="mt-1 max-h-80 overflow-auto whitespace-pre-wrap text-[11px]" data-testid="develop-instruction">
                  {prep.preview.prompts.join("\n\n---\n\n")}
                </pre>
              </details>
              <p className="text-xs text-mute">Each result is a new version. The original is never changed, and you can undo or restore in the Studio.</p>
              <div className="flex flex-wrap items-center gap-2">
                <Button tone="gold" disabled={busy} onClick={start}>
                  Start ({prep.preview.count} image{prep.preview.count > 1 ? "s" : ""})
                </Button>
                <Link className="underline" href={prep.studio_link}>
                  Open in the Studio
                </Link>
                {started && <span className="text-xs text-ok">{started} Results appear in the Studio and in this brand's artwork.</span>}
              </div>
            </div>
          )}
        </div>
      </div>
    </Card>
  );
}

"use client";

import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { BatchBanner, FollowButton, NewBadge, ReadButtons } from "@/components/Notify";
import { useBatchIds, useNotify, useUnread } from "@/lib/notify";
import { assetUrl, get, send, type UniverseDetail, type UniverseSummary } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Badge, Card, Empty, ErrorBox, Loading, PageHeader, cx, fullTime, input, when } from "@/components/ui";
import { JobForm } from "@/components/Jobs";

const STATUSES = ["exploring", "developing", "established", "dormant"] as const;
function str(v: unknown): string {
  if (typeof v === "string") return v;
  if (Array.isArray(v)) return v.map((x) => str(x)).join("; ");
  if (typeof v === "number" || typeof v === "boolean") return String(v);
  return "";
}

function Detail({ id, onChanged, opened }: { id: string; onChanged: () => void; opened: boolean }) {
  const u = useData(() => get<UniverseDetail>(`/universes/${id}`), [id]);
  const { operator } = useOperator();
  const { mark } = useNotify();
  const act = useAction();
  // Opening a universe shows its whole cast, so the universe and its characters become read.
  const loaded = opened && u.data?.id === id ? u.data : null;
  useEffect(() => {
    if (!loaded || !operator) return;
    void mark([{ type: "universe", id }, ...loaded.characters.map((c) => ({ type: "character", id: c.id }))]).catch(() => {});
  }, [loaded?.id, operator]);
  const [direction, setDirection] = useState("");
  const [count, setCount] = useState(4);
  const d = u.data;
  if (!d || d.id !== id) return u.error ? <ErrorBox error={u.error} /> : <Loading />;
  const setStatus = (status: string) =>
    act.run(async () => {
      u.setData(await send<UniverseDetail>("POST", `/universes/${id}/status`, { actor: operator, status }));
      onChanged();
    });
  const spec = d.spec as Record<string, unknown>;
  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold text-gold-hi">{d.name}</h2>
          <p className="text-sm text-mute">{d.logline}</p>
        </div>
        <select value={d.status} disabled={!operator || act.busy} onChange={(e) => void setStatus(e.target.value)} className={input} aria-label="Status">
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
      </div>
      <ErrorBox error={act.error} />
      <div className="mt-3 space-y-1 text-sm">
        {(["setting", "tone", "mythology", "factions", "visual_rules", "palette"] as const).map((k) =>
          spec[k] ? (
            <p key={k}>
              <span className="text-mute">{k.replaceAll("_", " ")}: </span>
              {str(spec[k])}
            </p>
          ) : null,
        )}
      </div>

      <div className="mt-4 text-[11px] uppercase tracking-[0.14em] text-gold">Cast</div>
      <div className="mt-2 grid gap-3 sm:grid-cols-2">
        {d.characters.map((c) => {
          const s = c.spec as Record<string, unknown>;
          return (
            <div key={c.id} className="rounded-md border border-line p-2">
              {c.reference_asset_id ? (
                <a href={assetUrl(c.reference_asset_id)} target="_blank" rel="noreferrer" title="Open the reference sheet">
                  <img src={assetUrl(c.reference_asset_id)} alt={`${c.name} reference sheet`} loading="lazy" className="art-surface aspect-square w-full rounded object-contain" />
                </a>
              ) : (
                <div className="flex aspect-square items-center justify-center rounded bg-coal text-xs text-mute">no reference sheet yet</div>
              )}
              <div className="mt-1 font-semibold">{c.name}</div>
              <div className="text-xs text-mute">{str(s.role)}</div>
              {s.signature_details ? <div className="mt-1 text-[11px] text-mute">Always: {str(s.signature_details)}</div> : null}
            </div>
          );
        })}
      </div>

      <div className="mt-4 text-[11px] uppercase tracking-[0.14em] text-gold">Make art set in {d.name}</div>
      <div className="mt-2">
        <JobForm
          submitLabel="Make artwork"
          body={() => ({
            kind: "make_art",
            mode: "character_design",
            universe_id: d.id,
            count,
            ...(direction.trim() ? { direction: direction.trim() } : {}),
          })}
          onFinished={() => void u.reload()}
          note="Character design mode, with this cast and its visual rules."
        >
          <div className="flex gap-2">
            <input
              type="number"
              min={1}
              max={12}
              value={count}
              onChange={(e) => setCount(Math.max(1, Math.min(12, Number(e.target.value) || 1)))}
              className={`${input} w-16`}
              aria-label="How many pieces"
            />
            <input value={direction} onChange={(e) => setDirection(e.target.value)} maxLength={500} placeholder="Scene or direction (optional)" className={`${input} flex-1`} />
          </div>
        </JobForm>
      </div>

      {d.artworks.length > 0 && (
        <>
          <div className="mt-4 text-[11px] uppercase tracking-[0.14em] text-gold">Artwork ({d.artworks.length})</div>
          <div className="mt-2 grid grid-cols-3 gap-2">
            {d.artworks.map((a) => (
              <Link key={a.id} href={`/artwork?id=${a.id}`} className="overflow-hidden rounded border border-line hover:border-gold/60">
                <img src={assetUrl(a.thumbnail_asset_id ?? a.master_asset_id)} alt={a.title} loading="lazy" className="art-surface aspect-square w-full object-contain" />
                <div className="truncate p-1 text-[11px]">{a.title}</div>
              </Link>
            ))}
          </div>
        </>
      )}
      <p className="mt-4 text-xs text-mute">Created {fullTime(d.created_at)}. Original world: no existing franchise is used.</p>
    </Card>
  );
}

function Universes() {
  const params = useSearchParams();
  const param = params.get("id");
  const batch = params.get("notification");
  const router = useRouter();
  const batchIds = useBatchIds(batch);
  const { summary } = useNotify();
  const unread = useUnread("universes");
  const list = useData(() => get<UniverseSummary[]>("/universes"), [summary?.counters.universes]);
  const [selected, setSelected] = useState<string | null>(null);
  const [opened, setOpened] = useState(false);
  useEffect(() => {
    if (param) setOpened(true);
  }, [param]);
  const [direction, setDirection] = useState("");
  const [characters, setCharacters] = useState(3);
  useEffect(() => {
    if (param) setSelected(param);
    else if (!selected && list.data?.[0]) setSelected(list.data[0].id);
  }, [param, list.data]);

  return (
    <div>
      <PageHeader
        title="Universes"
        intro="Original worlds and casts that stay consistent, so later artwork can return to the same characters."
      />
      <Card title="Create a universe" className="mb-4">
        <JobForm
          submitLabel="Create universe"
          body={() => ({ kind: "create_universe", characters, ...(direction.trim() ? { direction: direction.trim() } : {}) })}
          onFinished={() => void list.reload()}
          note="Writes the world and cast, then draws a reference sheet for each character."
        >
          <div className="flex flex-wrap gap-2">
            <label className="flex items-center gap-1 text-xs text-mute">
              <input
                type="number"
                min={2}
                max={5}
                value={characters}
                onChange={(e) => setCharacters(Math.max(2, Math.min(5, Number(e.target.value) || 3)))}
                className={`${input} w-16`}
              />
              characters
            </label>
            <input value={direction} onChange={(e) => setDirection(e.target.value)} maxLength={500} placeholder="Direction (optional)" className={`${input} flex-1`} />
          </div>
        </JobForm>
      </Card>
      <ErrorBox error={list.error} />
      {batch && <BatchBanner id={batch} onClear={() => router.push("/universes")} />}
      <div className="mb-3 flex justify-end">
        <ReadButtons items={[]} section="universes" />
      </div>
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,560px)]">
        <div>
          {list.data && list.data.length === 0 ? (
            <Empty>No universes yet. Create one above.</Empty>
          ) : (
            <div className="grid gap-3 sm:grid-cols-2">
              {(list.data?.some((u) => batchIds?.has(u.id)) ? list.data.filter((u) => batchIds?.has(u.id)) : list.data)?.map((u) => (
                <button
                  key={u.id}
                  onClick={() => {
                    setOpened(true);
                    setSelected(u.id);
                  }}
                  className={cx("flex gap-3 rounded-md border p-2 text-left transition", selected === u.id ? "border-gold" : "border-line hover:border-gold/60")}
                >
                  {u.cover_asset_id ? (
                    <img src={assetUrl(u.cover_asset_id)} alt="" loading="lazy" className="art-surface h-20 w-20 shrink-0 rounded object-contain" />
                  ) : (
                    <div className="h-20 w-20 shrink-0 rounded bg-coal" />
                  )}
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5 truncate font-semibold">
                      <NewBadge show={unread.has(`universe:${u.id}`)} />
                      <span className="truncate">{u.name}</span>
                      {(summary?.universes[u.id] ?? 0) > (unread.has(`universe:${u.id}`) ? 1 : 0) && (
                        <span className="text-[11px] font-normal text-gold">
                          {(summary?.universes[u.id] ?? 0) - (unread.has(`universe:${u.id}`) ? 1 : 0)} new
                        </span>
                      )}
                    </div>
                    <div className="line-clamp-2 text-xs text-mute">{u.logline}</div>
                    <div className="mt-1 flex items-center gap-1">
                      <Badge tone={u.status === "established" ? "gold" : "plain"}>{u.status}</Badge>
                      <span className="text-[11px] text-mute">
                        {u.character_count} characters · {u.artwork_count} artworks · {when(u.created_at)}
                      </span>
                    </div>
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>
        <div className="space-y-2">
          {selected && (
            <div className="flex justify-end">
              <FollowButton type="universe" id={selected} label="this universe" />
            </div>
          )}
          {selected ? <Detail key={selected} id={selected} opened={opened} onChanged={() => void list.reload()} /> : <Empty>Select a universe.</Empty>}
        </div>
      </div>
    </div>
  );
}

export default function UniversesPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Universes />
    </Suspense>
  );
}

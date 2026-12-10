"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { get, send, type ArtTopic, type ArtTopicList, type CreativeMode } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Badge, Button, Card, Empty, ErrorBox, Loading, PageHeader, cx, input, when } from "@/components/ui";
import { JobForm } from "@/components/Jobs";
import { NewBadge, ReadButtons } from "@/components/Notify";
import { useNotify, useUnread } from "@/lib/notify";

type Route = "original" | "fan_art" | "any";
const ROUTE_LABEL: Record<Route, string> = {
  original: "Original designs only (fan topics get an original take)",
  fan_art: "Fan art only (never cleared automatically)",
  any: "Both",
};
const IP_LABEL: Record<string, string> = {
  original: "original",
  fan_art: "fan art",
  public_domain: "public domain",
  reference_inspired: "reference-inspired",
};
const pretty = (s: string) => s.replaceAll("_", " ");
// Art modes that accept only one topic route (the API refuses the others; see routes.ROUTE_FOR_MODE).
const ROUTE_FOR_MODE: Record<string, Route> = { fan_art: "fan_art", original_anime: "original", character_design: "original" };
const fitsRoute = (mode: string, route: Route) => (ROUTE_FOR_MODE[mode] ?? route) === route;

function ipTone(basis: string): "warn" | "ok" | "plain" {
  if (basis === "fan_art") return "warn";
  return basis === "original" ? "ok" : "plain";
}

/** Lower-case words joined by underscores, at most 40 characters (the API's niche pattern). */
function nicheKey(text: string) {
  return text.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean).join("_").slice(0, 40);
}

function TopicRow({ t, onChanged, isNew }: Readonly<{ t: ArtTopic; onChanged: (t: ArtTopic) => void; isNew: boolean }>) {
  const { operator } = useOperator();
  const { mark } = useNotify();
  const act = useAction();
  const [open, setOpen] = useState(false);
  const toggle = () => {
    // Opening a topic's details is reading it.
    if (!open && isNew && operator) void mark([{ type: "topic", id: t.id }]).catch(() => {});
    setOpen(!open);
  };
  const flip = () =>
    act.run(async () => {
      onChanged(await send<ArtTopic>("POST", `/topics/${t.id}/status`, { actor: operator, status: t.status === "active" ? "retired" : "active" }));
    });
  return (
    <li className={cx("rounded-md border p-3", t.status === "retired" ? "border-line/50 opacity-70" : "border-line")} data-testid="art-topic">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <button type="button" onClick={toggle} className="text-left">
          <div className="flex flex-wrap items-center gap-2">
            <NewBadge show={isNew} />
            {t.next_rank != null && (
              <span className="rounded bg-gold/15 px-1.5 text-xs text-gold" title="Place in the order the next art run takes topics">
                #{t.next_rank}
              </span>
            )}
            <span className="font-medium">{t.name}</span>
            <Badge>{pretty(t.category)}</Badge>
            <Badge tone={ipTone(t.ip_basis)}>{IP_LABEL[t.ip_basis] ?? pretty(t.ip_basis)}</Badge>
          </div>
          {t.franchise && (
            <div className="mt-0.5 text-xs text-warn">
              {t.franchise}
              {t.owner ? `, owned by ${t.owner}` : ""}
            </div>
          )}
          <p className="mt-1 text-sm text-mute">{t.why_it_resonates}</p>
        </button>
        <div className="text-right text-xs text-mute">
          <div title="Resonance (model judgement, 1 to 5), discounted by how often and how recently the topic was used">
            score <span className="text-text">{t.score.toFixed(2)}</span> · resonance {t.resonance}/5
          </div>
          <div>
            used {t.used_count}×{t.last_used_at ? `, last ${when(t.last_used_at)}` : ""}
          </div>
          <Button small tone={t.status === "active" ? "plain" : "gold"} disabled={!operator || act.busy} onClick={() => void flip()}>
            {t.status === "active" ? "Retire" : "Bring back"}
          </Button>
        </div>
      </div>
      <ErrorBox error={act.error} />
      {open && (
        <div className="mt-2 space-y-1 border-t border-line/50 pt-2 text-xs">
          <p>
            <span className="text-mute">Motifs: </span>
            {t.visual_motifs.join(", ")}
          </p>
          {t.original_phrases.length > 0 && (
            <p>
              <span className="text-mute">Original phrases: </span>
              {t.original_phrases.map((p) => `“${p}”`).join(", ")}
            </p>
          )}
          <p>
            <span className="text-mute">Original route: </span>
            {t.original_route}
          </p>
          {t.popularity_note && (
            <p className="text-mute">
              Popularity (speculation, not verified): {t.popularity_note}
            </p>
          )}
        </div>
      )}
    </li>
  );
}

export default function TopicsPage() {
  const [niche, setNiche] = useState("gym_apparel");
  // Opened from a notification: show the niche the new topics belong to.
  useEffect(() => {
    const wanted = new URLSearchParams(window.location.search).get("niche");
    if (wanted) setNiche(wanted);
  }, []);
  const [status, setStatus] = useState<"active" | "retired" | "all">("active");
  const [route, setRoute] = useState<Route>("original");
  const unread = useUnread("topics");
  const { summary } = useNotify();
  // Reload when topics are discovered elsewhere (another window, a background job).
  const list = useData(
    () => get<ArtTopicList>("/topics", { niche, status, route: status === "retired" ? undefined : route }),
    [niche, status, route, summary?.counters.topics],
  );
  const modes = useData(() => get<CreativeMode[]>("/modes"), []);
  const [findCount, setFindCount] = useState(12);
  const [findDirection, setFindDirection] = useState("");
  const [newNiche, setNewNiche] = useState("");
  const [artCount, setArtCount] = useState(4);
  const [mode, setMode] = useState("");
  const artModes = (modes.data ?? []).filter((m) => m.kind === "artwork" && fitsRoute(m.name, route));
  // A mode filtered out by a route change falls back to the first enabled mode that fits.
  const chosen = artModes.find((m) => m.name === mode) ?? artModes.find((m) => m.enabled) ?? artModes[0];
  const nicheFor = nicheKey(newNiche.trim() || niche);
  const ready = (list.data?.topics ?? []).filter((t) => t.next_rank != null).length;
  const readyText = ready === 0 ? "No topics for this route yet: find some first." : `${ready} ready for this route.`;
  const emptyText = status === "retired" ? "No retired topics." : `No topics for ${pretty(niche)} yet. Find some above.`;
  const update = (t: ArtTopic) => {
    if (!list.data) return;
    // A topic changed status: reload so ranks follow, keeping the row in place meanwhile.
    list.setData({ ...list.data, topics: list.data.topics.map((x) => (x.id === t.id ? t : x)) });
    void list.reload();
  };

  return (
    <div>
      <PageHeader
        title="Art Topics"
        intro="The topic library that themed art is drawn from, for example gym apparel. Each art run takes the best-scoring topics, one category at a time, and a used topic scores lower for about a month so the factory keeps moving to topics it hasn't used."
      />
      <div className="mb-4 grid gap-4 lg:grid-cols-2">
        <Card title="Find new topics">
          <JobForm
            submitLabel="Find topics"
            disabled={!nicheFor}
            body={() => ({ kind: "discover_topics", niche: nicheFor, count: findCount, ...(findDirection.trim() ? { direction: findDirection.trim() } : {}) })}
            onFinished={() => void list.reload()}
            note="Uses your Claude plan. Topics it already knows are skipped. Fan-art topics always name the franchise and its owner and come with an original route."
          >
            <div className="flex flex-wrap gap-2">
              <input value={newNiche} onChange={(e) => setNewNiche(e.target.value)} maxLength={40} placeholder={`Niche (default: ${pretty(niche)})`} className={`${input} w-56`} aria-label="Niche" />
              <label className="flex items-center gap-1 text-xs text-mute">
                <input type="number" min={1} max={30} value={findCount} onChange={(e) => setFindCount(Math.max(1, Math.min(30, Number(e.target.value) || 12)))} className={`${input} w-16`} aria-label="How many topics" />
                <span>topics (max 30)</span>
              </label>
            </div>
            <input value={findDirection} onChange={(e) => setFindDirection(e.target.value)} maxLength={500} placeholder="Focus (optional), e.g. anime training arcs" className={`${input} w-full`} />
          </JobForm>
        </Card>
        <Card title="Make art from these topics">
          <JobForm
            submitLabel={`Make ${artCount} piece${artCount === 1 ? "" : "s"}`}
            disabled={!chosen?.enabled || ready === 0}
            body={() => (chosen ? { kind: "make_art", mode: chosen.name, count: artCount, niche, route } : null)}
            onFinished={() => void list.reload()}
            note={
              <>
                One piece per topic, in the order shown (#1 first); the topics are marked used. Uses your Claude and ChatGPT plans. Results appear in the{" "}
                <Link href="/artwork" className="text-gold hover:underline">
                  Artwork Library
                </Link>
                .
              </>
            }
          >
            <div className="flex flex-wrap gap-2">
              <select value={chosen?.name ?? ""} onChange={(e) => setMode(e.target.value)} className={input} aria-label="Creative mode">
                {artModes.map((m) => (
                  <option key={m.name} value={m.name}>
                    {pretty(m.name)}
                    {m.enabled ? "" : " (off)"}
                  </option>
                ))}
              </select>
              <label className="flex items-center gap-1 text-xs text-mute">
                <input type="number" min={1} max={12} value={artCount} onChange={(e) => setArtCount(Math.max(1, Math.min(12, Number(e.target.value) || 4)))} className={`${input} w-16`} aria-label="How many pieces" />
                <span>pieces (max 12)</span>
              </label>
            </div>
            <p className="text-xs text-mute">
              {chosen && !chosen.enabled ? "This mode is switched off; switch it on under Settings. " : ""}
              {readyText}
            </p>
          </JobForm>
        </Card>
      </div>

      <div className="mb-3 flex flex-wrap items-center gap-2">
        <select value={niche} onChange={(e) => setNiche(e.target.value)} className={input} aria-label="Niche shown">
          {[...new Set([niche, ...(list.data?.niches ?? []).map((n) => n.value)])].map((n) => (
            <option key={n} value={n}>
              {pretty(n)}
              {list.data?.niches.find((x) => x.value === n) ? ` (${list.data.niches.find((x) => x.value === n)!.count})` : ""}
            </option>
          ))}
        </select>
        <select value={status} onChange={(e) => setStatus(e.target.value as typeof status)} className={input} aria-label="Status shown">
          <option value="active">Active topics</option>
          <option value="retired">Retired topics</option>
          <option value="all">All topics</option>
        </select>
        {status !== "retired" && (
          <select value={route} onChange={(e) => setRoute(e.target.value as Route)} className={input} aria-label="Route">
            {(Object.keys(ROUTE_LABEL) as Route[]).map((r) => (
              <option key={r} value={r}>
                {ROUTE_LABEL[r]}
              </option>
            ))}
          </select>
        )}
      </div>
      <ErrorBox error={list.error} />
      {unread.size > 0 && (
        <div className="mb-2 flex items-center justify-end gap-2 text-xs text-gold">
          {unread.size} new topics
          <ReadButtons items={[]} section="topics" />
        </div>
      )}
      {!list.data && <Loading />}
      {list.data?.topics.length === 0 && <Empty>{emptyText}</Empty>}
      {list.data && list.data.topics.length > 0 && (
        <ul className="space-y-2">
          {list.data.topics.map((t) => (
            <TopicRow key={t.id} t={t} onChanged={update} isNew={unread.has(`topic:${t.id}`)} />
          ))}
        </ul>
      )}
    </div>
  );
}

"use client";

import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { get, type IdeaPage, type Themes } from "@/lib/api";
import { useData, useOperator } from "@/lib/hooks";
import { useNotify } from "@/lib/notify";
import { BatchBanner, ReadButtons, ShowFilter, type Show } from "@/components/Notify";
import { SelectionBar } from "@/components/Concept";
import { cx } from "@/components/ui";
import { Button, Empty, ErrorBox, IdeaCard, LANE_LABEL, LAYER_LABEL, Loading, PageHeader, input } from "@/components/ui";

const PAGE = 48;

export default function IdeaLibraryPage() {
  return (
    <Suspense fallback={<Loading />}>
      <IdeaLibrary />
    </Suspense>
  );
}

function IdeaLibrary() {
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [lane, setLane] = useState("");
  const [layer, setLayer] = useState("");
  const [theme, setTheme] = useState("");
  const [status, setStatus] = useState("active");
  const [offset, setOffset] = useState(0);
  const [picking, setPicking] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);

  const [show, setShow] = useState<Show>("all");
  const params = useSearchParams();
  const router = useRouter();
  const themeParam = params.get("theme");
  const batch = params.get("notification");
  const { operator } = useOperator();
  const { summary, mark } = useNotify();
  useEffect(() => {
    if (themeParam) setTheme(themeParam);
  }, [themeParam]);
  // Opening a category from its notification (or the Categories page) counts as opening it.
  useEffect(() => {
    if (themeParam && operator) void mark([{ type: "theme", id: themeParam }]).catch(() => {});
  }, [themeParam, operator, mark]);

  const themes = useData(() => get<Themes>("/themes"));
  const page = useData(
    () =>
      get<IdeaPage>("/ideas", {
        q: query,
        lane,
        layer,
        theme,
        status,
        limit: PAGE,
        offset,
        viewer: operator || undefined,
        show: operator ? show : "all",
        notification: batch ?? undefined,
      }),
    [query, lane, layer, theme, status, offset, operator, show, batch],
  );
  // New badges follow the live counter without reloading the page of ideas.
  useEffect(() => {
    if (page.data) void page.reload();
  }, [summary?.counters.ideas]);

  const reset = (fn: () => void) => {
    fn();
    setOffset(0);
  };

  return (
    <div>
      <PageHeader
        title="Idea Library"
        intro="Every idea the factory has kept. Search by words or meaning; filter by lane, layer or category."
      />
      <form
        className="mb-5 flex flex-wrap items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          reset(() => setQuery(q));
        }}
      >
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search, e.g. anniversary gifts for churches"
          className={`${input} min-w-72 flex-1`}
        />
        <Button type="submit" tone="gold">
          Search
        </Button>
        <select value={lane} onChange={(e) => reset(() => setLane(e.target.value))} className={input}>
          <option value="">All lanes</option>
          {Object.entries(LANE_LABEL).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
        <select value={layer} onChange={(e) => reset(() => setLayer(e.target.value))} className={input}>
          <option value="">All layers</option>
          {Object.entries(LAYER_LABEL).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
        <select value={theme} onChange={(e) => reset(() => setTheme(e.target.value))} className={`${input} max-w-64`}>
          <option value="">All categories</option>
          {themes.data?.themes.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name} ({t.ideas})
            </option>
          ))}
        </select>
        <select value={status} onChange={(e) => reset(() => setStatus(e.target.value))} className={input}>
          <option value="active">Active</option>
          <option value="archived">Archived</option>
          <option value="duplicate">Duplicates</option>
          <option value="quarantined">Quarantined</option>
        </select>
        <ShowFilter value={show} onChange={(v) => reset(() => setShow(v))} />
      </form>
      {batch && <BatchBanner id={batch} onClear={() => router.push("/ideas")} />}

      <ErrorBox error={page.error} />
      {page.loading && !page.data ? (
        <Loading />
      ) : page.data && page.data.items.length === 0 ? (
        <Empty>No ideas match.</Empty>
      ) : (
        page.data && (
          <>
            <div className="mb-3 flex flex-wrap items-center gap-2 text-xs text-mute">
              {query ? `${page.data.items.length} best matches for “${query}”` : `${page.data.total} ideas`}
              <Button
                small
                tone={picking ? "gold" : "plain"}
                onClick={() => {
                  setPicking(!picking);
                  setPicked([]);
                }}
              >
                {picking ? "Done selecting" : "Select several"}
              </Button>
              <ReadButtons items={picked.map((id) => ({ type: "idea", id }))} section="ideas" />
            </div>
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
              {page.data.items.map((i) =>
                picking ? (
                  <button
                    key={i.id}
                    type="button"
                    aria-pressed={picked.includes(i.id)}
                    onClick={() => setPicked((p) => (p.includes(i.id) ? p.filter((x) => x !== i.id) : [...p, i.id]))}
                    className={cx("rounded-lg border p-3 text-left text-sm", picked.includes(i.id) ? "border-gold bg-gold/5" : "border-line bg-panel hover:border-gold/60")}
                  >
                    <span className="mr-1 text-gold">{picked.includes(i.id) ? "✓" : "○"}</span>
                    {i.title}
                    <p className="mt-1 line-clamp-2 text-xs text-mute">{i.summary}</p>
                  </button>
                ) : (
                  <IdeaCard key={i.id} idea={i} />
                ),
              )}
            </div>
            <SelectionBar items={picked.map((id) => ({ kind: "idea" as const, id }))} clear={() => setPicked([])} />
            {!query && page.data.total != null && page.data.total > PAGE && (
              <div className="mt-5 flex items-center justify-center gap-3 text-sm">
                <Button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
                  Previous
                </Button>
                <span className="text-mute">
                  {offset + 1}–{Math.min(offset + PAGE, page.data.total)} of {page.data.total}
                </span>
                <Button disabled={offset + PAGE >= page.data.total} onClick={() => setOffset(offset + PAGE)}>
                  Next
                </Button>
              </div>
            )}
          </>
        )
      )}
    </div>
  );
}

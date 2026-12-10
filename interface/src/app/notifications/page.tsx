"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { CATEGORY_LABEL, NotificationRow, useOpenNotification } from "@/components/Notify";
import { Button, Card, Empty, ErrorBox, Loading, PageHeader, cx, input } from "@/components/ui";
import { get, send, type S } from "@/lib/api";
import { useOperator } from "@/lib/hooks";
import { useNotify, type Follow, type Notification, type NotificationPage, type Preferences } from "@/lib/notify";

const VIEWS = [
  { value: "all", label: "All" },
  { value: "unread", label: "Unread" },
  { value: "following", label: "Following" },
  { value: "operational", label: "Errors, limits and budget" },
] as const;

const PRIORITIES = ["low", "normal", "high", "critical"] as const;

/** The items one grouped notification stands for, each with its own new/read state. */
function GroupItems({ id, revision }: { id: number; revision: string }) {
  const { operator } = useOperator();
  const [batch, setBatch] = useState<S["Batch"] | null>(null);
  useEffect(() => {
    if (!operator) return;
    void get<S["Batch"]>(`/notifications/${id}/items`, { operator })
      .then(setBatch)
      .catch(() => setBatch(null));
  }, [id, operator, revision]);
  if (!batch) return <p className="px-10 py-2 text-xs text-mute">Loading items…</p>;
  if (!batch.items.length) return <p className="px-10 py-2 text-xs text-mute">No items are listed for this one.</p>;
  return (
    <ul className="space-y-0.5 px-10 py-2 text-xs">
      {batch.items.slice(0, 50).map((it) => (
        <li key={`${it.type}:${it.id}`} className="flex items-center gap-2">
          <span className={cx("h-1.5 w-1.5 rounded-full", it.new ? "bg-gold" : "bg-line")} />
          <Link href={it.link} className="truncate text-text/90 hover:text-gold">
            {it.title || it.type}
          </Link>
        </li>
      ))}
      {batch.items.length > 50 && (
        <li className="text-mute">
          and {batch.items.length - 50} more:{" "}
          <Link href={batch.notification.link} className="text-gold">
            open them all
          </Link>
        </li>
      )}
    </ul>
  );
}

function List() {
  const { operator } = useOperator();
  const { summary, refresh, prefs } = useNotify();
  // Grouping off: every batch is listed item by item under its line.
  const expandAll = prefs?.grouping === false;
  const openNote = useOpenNotification();
  const [view, setView] = useState<string>("all");
  const [category, setCategory] = useState("");
  const [priority, setPriority] = useState("");
  const [page, setPage] = useState<NotificationPage | null>(null);
  const [more, setMore] = useState<Notification[]>([]);
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [open, setOpen] = useState<Set<number>>(new Set());
  const [error, setError] = useState<string | null>(null);

  const prefsKey = JSON.stringify(prefs ?? null);
  useEffect(() => {
    if (!operator) return;
    setMore([]);
    void get<NotificationPage>("/notifications", { operator, show: view, category, priority, limit: 50 })
      .then((p) => {
        setPage(p);
        setError(null);
      })
      .catch((e: Error) => setError(e.message));
    // Saved preferences change what is visible even when no count changes.
  }, [operator, view, category, priority, summary?.changed, summary?.unread_notifications, prefsKey]);

  const items = [...(page?.items ?? []), ...more];
  const loadMore = () => {
    const last = items.at(-1);
    if (!last || !operator) return;
    void get<NotificationPage>("/notifications", { operator, show: view, category, priority, limit: 50, before: last.id })
      .then((p) => setMore((m) => [...m, ...p.items.filter((x) => !items.some((y) => y.id === x.id))]))
      .catch((e: Error) => setError(e.message));
  };
  const markIds = (ids: number[] | "all", read: boolean, withItems = false) => {
    if (!operator) return;
    void send<NotificationPage>("POST", "/notifications/read", {
      actor: operator,
      ...(ids === "all" ? { all: true } : { ids }),
      read,
      items: withItems,
    })
      .then(() => {
        setPicked(new Set());
        refresh();
      })
      .catch((e: Error) => setError(e.message));
  };
  const toggle = (set: Set<number>, id: number) => {
    const next = new Set(set);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    return next;
  };

  if (!operator) return <Empty>Choose who you are at the bottom of the menu to see your notifications.</Empty>;
  return (
    <Card
      title={`Notifications (${page?.unread ?? 0} unread)`}
      right={
        <span className="flex flex-wrap gap-1">
          {picked.size > 0 && (
            <>
              <Button small onClick={() => markIds([...picked], true)}>
                Mark {picked.size} read
              </Button>
              <Button small onClick={() => markIds([...picked], false)}>
                Mark {picked.size} unread
              </Button>
              <Button small tone="ghost" onClick={() => markIds([...picked], true, true)} title="Also mark every item in them as opened">
                Read with their items
              </Button>
            </>
          )}
          <Button small tone="ghost" disabled={!page?.unread} onClick={() => markIds("all", true)}>
            Mark all read
          </Button>
        </span>
      }
    >
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="flex flex-wrap gap-1" role="tablist">
          {VIEWS.map((v) => (
            <button
              key={v.value}
              type="button"
              role="tab"
              aria-selected={view === v.value}
              onClick={() => setView(v.value)}
              className={cx(
                "rounded-md border px-2.5 py-1 text-xs",
                view === v.value ? "border-gold bg-gold/10 text-gold" : "border-line text-mute hover:text-text",
              )}
            >
              {v.label}
            </button>
          ))}
        </div>
        <select value={category} onChange={(e) => setCategory(e.target.value)} className={input} aria-label="Category">
          <option value="">Every category</option>
          {Object.entries(CATEGORY_LABEL).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
        <select value={priority} onChange={(e) => setPriority(e.target.value)} className={input} aria-label="Priority">
          <option value="">Any priority</option>
          {PRIORITIES.map((p) => (
            <option key={p} value={p}>
              {p} only
            </option>
          ))}
        </select>
        {items.length > 0 && (
          <label className="ml-auto flex items-center gap-1 text-xs text-mute">
            <input
              type="checkbox"
              className="accent-[#c9a24a]"
              checked={picked.size === items.length}
              onChange={() => setPicked(picked.size === items.length ? new Set() : new Set(items.map((i) => i.id)))}
            />
            Select all shown
          </label>
        )}
      </div>
      <ErrorBox error={error} />
      {!page ? (
        <Loading />
      ) : items.length === 0 ? (
        <p className="text-sm text-mute">Nothing here.</p>
      ) : (
        <div className="overflow-hidden rounded-md border border-line">
          {items.map((n) => (
            <div key={n.id}>
              <div className="flex items-start">
                <div className="min-w-0 flex-1">
                  <NotificationRow n={n} onOpen={openNote} picked={picked.has(n.id)} onPick={() => setPicked(toggle(picked, n.id))} />
                </div>
                {n.count > 1 && !expandAll && (
                  <button
                    type="button"
                    className="shrink-0 px-3 py-2 text-xs text-gold hover:text-gold-hi"
                    onClick={() => setOpen(toggle(open, n.id))}
                    aria-expanded={open.has(n.id)}
                  >
                    {open.has(n.id) ? "Hide" : `Show ${n.count}`}
                  </button>
                )}
              </div>
              {n.count > 1 && (expandAll || open.has(n.id)) && <GroupItems id={n.id} revision={n.updated_at} />}
            </div>
          ))}
        </div>
      )}
      {page && page.items.length === 50 && (
        <div className="mt-2">
          <Button small tone="ghost" onClick={loadMore}>
            Load older
          </Button>
        </div>
      )}
    </Card>
  );
}

function DigestCard() {
  const { operator } = useOperator();
  const { prefs } = useNotify();
  const [period, setPeriod] = useState<"day" | "week">("day");
  const [digest, setDigest] = useState<S["Digest"] | null>(null);
  useEffect(() => {
    if (!operator) return;
    void get<S["Digest"]>("/notifications/digest", { operator, period })
      .then(setDigest)
      .catch(() => setDigest(null));
  }, [operator, period]);
  if (!operator || (prefs && !prefs.daily_summary && !prefs.weekly_summary)) return null;
  return (
    <Card
      title={period === "day" ? "Last 24 hours" : "Last 7 days"}
      right={
        <span className="flex gap-1">
          <Button small tone={period === "day" ? "gold" : "ghost"} onClick={() => setPeriod("day")}>
            Day
          </Button>
          <Button small tone={period === "week" ? "gold" : "ghost"} onClick={() => setPeriod("week")}>
            Week
          </Button>
        </span>
      }
    >
      {!digest ? (
        <Loading />
      ) : digest.lines.length === 0 ? (
        <p className="text-sm text-mute">Nothing new in this period.</p>
      ) : (
        <ul className="space-y-1 text-sm">
          {digest.lines.map((l) => (
            <li key={l.kind} className="flex items-baseline justify-between gap-2">
              <Link href={l.link} className="text-text hover:text-gold">
                {l.label}
              </Link>
              <span className="text-xs text-mute">{CATEGORY_LABEL[l.category] ?? l.category}</span>
            </li>
          ))}
        </ul>
      )}
      <p className="mt-2 text-[11px] text-mute">A summary of what the factory made and what happened. Shown here on demand; nothing is emailed.</p>
    </Card>
  );
}

function Toggle({ label, hint, checked, onChange }: { label: string; hint?: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="flex items-start gap-2 text-sm">
      <input type="checkbox" className="mt-1 accent-[#c9a24a]" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span>
        <span className="text-text">{label}</span>
        {hint && <span className="block text-xs text-mute">{hint}</span>}
      </span>
    </label>
  );
}

function PreferencesCard() {
  const { operator } = useOperator();
  const { prefs, setPrefs } = useNotify();
  const [draft, setDraft] = useState<Preferences | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [permission, setPermission] = useState<string>(typeof Notification !== "undefined" ? Notification.permission : "unsupported");
  useEffect(() => setDraft(prefs), [prefs]);
  if (!operator) return null;
  if (!draft) return <Loading />;
  const set = <K extends keyof Preferences>(k: K, v: Preferences[K]) => {
    setDraft({ ...draft, [k]: v });
    setSaved(null);
  };
  const save = () =>
    void send<Preferences>("PUT", "/notifications/preferences", { actor: operator, prefs: draft })
      .then((p) => {
        setPrefs(p);
        setSaved(`Saved for ${operator}.`);
        setError(null);
      })
      .catch((e: Error) => setError(e.message));
  const askDesktop = () => {
    if (typeof Notification === "undefined") return;
    void Notification.requestPermission().then((p) => {
      setPermission(p);
      if (p === "granted") set("desktop", true);
    });
  };
  return (
    <Card title={`Preferences for ${operator}`} right={<Button small tone="gold" onClick={save}>Save</Button>}>
      <ErrorBox error={error} />
      {saved && <p className="mb-2 text-xs text-ok">{saved}</p>}
      <div className="space-y-4">
        <div>
          <h4 className="mb-1 text-xs font-semibold uppercase tracking-[0.14em] text-mute">Notify me about</h4>
          <div className="grid gap-1 sm:grid-cols-2">
            {Object.entries(CATEGORY_LABEL).map(([k, v]) => (
              <Toggle
                key={k}
                label={v}
                checked={draft.categories[k] ?? true}
                onChange={(on) => set("categories", { ...draft.categories, [k]: on })}
              />
            ))}
          </div>
          <label className="mt-2 flex items-center gap-2 text-sm">
            Lowest priority shown
            <select value={draft.min_priority} onChange={(e) => set("min_priority", e.target.value as Preferences["min_priority"])} className={input}>
              {PRIORITIES.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
          </label>
          <p className="mt-1 text-xs text-mute">Counters on the sidebar still count new content; these choices decide what shows in the bell and here.</p>
        </div>
        <div className="space-y-1.5">
          <h4 className="text-xs font-semibold uppercase tracking-[0.14em] text-mute">How</h4>
          <Toggle label="Live updates" hint="Counters and the bell update the moment something is saved. Off: they refresh every minute." checked={draft.realtime} onChange={(v) => set("realtime", v)} />
          <Toggle
            label="Group large batches"
            hint="On: 100 ideas from one run show as one line you can expand. Off: every item is listed under its batch. Each item keeps its own new/read state either way."
            checked={draft.grouping} onChange={(v) => set("grouping", v)} />
          <Toggle
            label="Pop-ups for important alerts"
            hint="Errors, usage limits, budget warnings and things you follow. Routine work never pops up."
            checked={draft.critical_alerts}
            onChange={(v) => set("critical_alerts", v)}
          />
          <Toggle label="Sound for important alerts" checked={draft.sound} onChange={(v) => set("sound", v)} />
          <div className="flex flex-wrap items-center gap-2">
            <Toggle
              label="Desktop notifications"
              hint="Only while the app is open in a browser tab."
              checked={draft.desktop}
              onChange={(v) => (v && permission !== "granted" ? askDesktop() : set("desktop", v))}
            />
            {permission === "denied" && <span className="text-xs text-warn">The browser blocks them; allow them in its site settings.</span>}
            {permission === "unsupported" && <span className="text-xs text-mute">This browser has no desktop notifications.</span>}
          </div>
          <Toggle label="Daily summary" checked={draft.daily_summary} onChange={(v) => set("daily_summary", v)} />
          <Toggle label="Weekly summary" checked={draft.weekly_summary} onChange={(v) => set("weekly_summary", v)} />
          <label className="flex items-center gap-2 text-sm">
            Keep read notifications for
            <input
              type="number"
              min={7}
              max={365}
              value={draft.retention_days}
              onChange={(e) => set("retention_days", Math.max(7, Math.min(365, Number(e.target.value) || 90)))}
              className={cx(input, "w-20")}
            />
            days
          </label>
        </div>
      </div>
    </Card>
  );
}

const TARGET_LINK: Record<string, (id: string) => string> = {
  project: (id) => `/projects?id=${id}`,
  brand: (id) => `/brands?id=${id}`,
  universe: (id) => `/universes?id=${id}`,
  theme: (id) => `/ideas?theme=${id}`,
  area: () => "/generate",
};

function FollowsCard() {
  const { operator } = useOperator();
  const { refresh } = useNotify();
  const [list, setList] = useState<Follow[] | null>(null);
  useEffect(() => {
    if (!operator) return;
    void get<Follow[]>("/notifications/follows", { operator })
      .then(setList)
      .catch(() => setList([]));
  }, [operator]);
  if (!operator) return null;
  const change = (f: Follow, mode: string) =>
    void send<Follow[]>("PUT", "/notifications/follows", { actor: operator, target_type: f.target_type, target_id: f.target_id, mode })
      .then((l) => {
        setList(l);
        refresh();
      })
      .catch(() => {});
  return (
    <Card title="Following and muted">
      {!list ? (
        <Loading />
      ) : list.length === 0 ? (
        <p className="text-sm text-mute">
          Nothing yet. Use the Notifications menu on a project, brand, universe or category to follow it (its news stands out) or mute it (no counters, no notifications).
        </p>
      ) : (
        <ul className="space-y-1.5 text-sm">
          {list.map((f) => (
            <li key={`${f.target_type}:${f.target_id}`} className="flex flex-wrap items-center gap-2">
              <span className="w-16 text-xs uppercase text-mute">{f.target_type}</span>
              <Link href={TARGET_LINK[f.target_type]?.(f.target_id) ?? "/"} className="min-w-0 flex-1 truncate text-text hover:text-gold">
                {f.name ?? f.target_id}
              </Link>
              <select value={f.mode} onChange={(e) => change(f, e.target.value)} className={cx(input, "py-1 text-xs")} aria-label="Mode">
                <option value="follow">Following</option>
                <option value="mute">Muted</option>
                <option value="none">Normal</option>
              </select>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export default function NotificationsPage() {
  const { live } = useNotify();
  return (
    <>
      <PageHeader
        title="Notification Center"
        intro={
          <>
            Everything new the factory saved, and anything that needs you. Each person has their own read state: opening a section doesn&apos;t mark
            its items read; opening an item does.{" "}
            <span className={live ? "text-ok" : "text-mute"}>{live ? "● Live" : "○ Refreshing every few seconds"}</span>
          </>
        }
      />
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <List />
        <div className="space-y-4">
          <DigestCard />
          <FollowsCard />
          <PreferencesCard />
        </div>
      </div>
    </>
  );
}

"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { get, send, type S } from "@/lib/api";
import { useOperator } from "@/lib/hooks";
import { useNotify, type Follow, type ItemRef, type Notification, type NotificationPage } from "@/lib/notify";
import { Button, cx, input, when } from "./ui";

export const PRIORITY_TONE: Record<string, string> = {
  critical: "border-bad bg-bad/15 text-bad",
  high: "border-warn/70 bg-warn/10 text-warn",
  normal: "border-line text-mute",
  low: "border-line/60 text-mute/70",
};

export const CATEGORY_LABEL: Record<string, string> = {
  creative: "Creative",
  review: "Review",
  workflow: "Workflow",
  operations: "Operations",
  subscription: "Subscription",
  budget: "Budget",
  error: "Error",
  research: "Research",
  recommendation: "Recommendation",
};

const OPERATIONAL = new Set(["error", "subscription", "operations", "budget"]);

/** The count beside a sidebar section. */
export function NavCount({ n, tone = "gold" }: { n: number | undefined; tone?: "gold" | "bad" }) {
  if (!n) return null;
  return (
    <span
      className={cx(
        "ml-2 inline-block min-w-[1.25rem] rounded-full px-1.5 text-center text-[10px] font-semibold",
        tone === "bad" ? "bg-bad text-ink" : "bg-gold text-ink",
      )}
      aria-label={`${n} new`}
    >
      {n > 999 ? "999+" : n}
    </span>
  );
}

/** A "New" mark on an item that this person has not opened yet. */
export function NewBadge({ show, className }: { show: boolean | undefined; className?: string }) {
  if (!show) return null;
  return (
    <span
      className={cx(
        "rounded-sm bg-gold px-1 py-px text-[9px] font-bold uppercase tracking-wider text-ink shadow",
        className,
      )}
    >
      New
    </span>
  );
}

export const SHOW_OPTIONS = [
  { value: "all", label: "All content" },
  { value: "new", label: "New and unread" },
  { value: "recent", label: "Made in the last 24 hours" },
  { value: "updated", label: "Updated in the last 7 days" },
  { value: "viewed", label: "Previously viewed" },
] as const;
export type Show = (typeof SHOW_OPTIONS)[number]["value"];

export function ShowFilter({ value, onChange }: { value: string; onChange: (v: Show) => void }) {
  return (
    <select value={value} onChange={(e) => onChange(e.target.value as Show)} className={input} aria-label="Show">
      {SHOW_OPTIONS.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  );
}

/** Banner when a page shows one notification's batch ("the 100 ideas from that run"). */
export function BatchBanner({ id, onClear }: { id: string; onClear: () => void }) {
  const { operator } = useOperator();
  const [title, setTitle] = useState<string | null>(null);
  useEffect(() => {
    if (!operator) return;
    void get<S["Batch"]>(`/notifications/${id}/items`, { operator })
      .then((b) => setTitle(`${b.notification.title} · ${when(b.notification.updated_at)}`))
      .catch(() => setTitle("a notification"));
  }, [id, operator]);
  return (
    <div className="mb-4 flex flex-wrap items-center gap-2 rounded-md border border-gold/40 bg-gold/5 px-3 py-2 text-sm text-gold">
      <span>
        Showing the items from <strong>{title ?? "…"}</strong>
      </span>
      <Button small tone="ghost" onClick={onClear}>
        Show everything
      </Button>
    </div>
  );
}

/** Mark the given items read or unread, plus "everything new here". */
export function ReadButtons({ items, section, filter }: { items: ItemRef[]; section?: string; filter?: { project_id?: string; brand_id?: string } }) {
  const { mark, refresh } = useNotify();
  const { operator } = useOperator();
  const [busy, setBusy] = useState(false);
  const run = (fn: () => Promise<unknown>) => {
    setBusy(true);
    void fn()
      .catch(() => {})
      .finally(() => setBusy(false));
  };
  return (
    <span className="inline-flex flex-wrap gap-1">
      {items.length > 0 && (
        <>
          <Button small disabled={busy || !operator} onClick={() => run(() => mark(items, true))}>
            Mark {items.length} read
          </Button>
          <Button small disabled={busy || !operator} onClick={() => run(() => mark(items, false, section))}>
            Mark {items.length} unread
          </Button>
        </>
      )}
      {section && (
        <Button
          small
          tone="ghost"
          disabled={busy || !operator}
          onClick={() =>
            run(async () => {
              await send("POST", "/notifications/section-read", { actor: operator, section, ...filter });
              refresh();
            })
          }
        >
          Mark all new here read
        </Button>
      )}
    </span>
  );
}

/** Follow (stand out in alerts) or mute (no counters, no notifications) one thing. */
export function FollowButton({ type, id, label }: { type: Follow["target_type"]; id: string; label?: string }) {
  const { operator } = useOperator();
  const { refresh } = useNotify();
  const [mode, setMode] = useState<string>("none");
  useEffect(() => {
    if (!operator) return;
    void get<Follow[]>("/notifications/follows", { operator })
      .then((fs) => setMode(fs.find((f) => f.target_type === type && f.target_id === id)?.mode ?? "none"))
      .catch(() => {});
  }, [operator, type, id]);
  const set = (next: string) => {
    if (!operator) return;
    void send<Follow[]>("PUT", "/notifications/follows", { actor: operator, target_type: type, target_id: id, mode: next })
      .then((fs) => {
        setMode(fs.find((f) => f.target_type === type && f.target_id === id)?.mode ?? "none");
        refresh();
      })
      .catch(() => {});
  };
  return (
    <select
      value={mode}
      onChange={(e) => set(e.target.value)}
      disabled={!operator}
      className={cx(input, "py-1 text-xs")}
      title={`Notifications for ${label ?? "this"}`}
      aria-label={`Notifications for ${label ?? type}`}
    >
      <option value="none">Notifications: normal</option>
      <option value="follow">Following</option>
      <option value="mute">Muted</option>
    </select>
  );
}

export function NotificationRow({
  n,
  onOpen,
  compact,
  picked,
  onPick,
}: {
  n: Notification;
  onOpen: (n: Notification) => void;
  compact?: boolean;
  picked?: boolean;
  onPick?: () => void;
}) {
  const ops = OPERATIONAL.has(n.category);
  return (
    <div
      className={cx(
        "flex items-start gap-2 border-b border-line/60 px-3 py-2 text-sm last:border-b-0",
        !n.read && "bg-gold/[0.04]",
        ops && !n.read && "border-l-2 border-l-bad/70",
      )}
    >
      {onPick && <input type="checkbox" checked={!!picked} onChange={onPick} className="mt-1 accent-[#c9a24a]" aria-label="Select" />}
      <span className={cx("mt-1.5 h-2 w-2 shrink-0 rounded-full", n.read ? "bg-transparent" : ops ? "bg-bad" : "bg-gold")} />
      <button type="button" onClick={() => onOpen(n)} className="min-w-0 flex-1 text-left">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className={cx("font-medium", n.read ? "text-text/80" : "text-text")}>{n.title}</span>
          {n.priority !== "normal" && (
            <span className={cx("rounded border px-1 text-[10px] uppercase", PRIORITY_TONE[n.priority])}>{n.priority}</span>
          )}
          {n.following && <span className="text-[10px] uppercase text-gold">following</span>}
        </div>
        {n.description && <p className={cx("text-xs text-mute", compact && "line-clamp-2")}>{n.description}</p>}
        <div className="mt-0.5 flex flex-wrap gap-x-2 text-[11px] text-mute/80">
          <span>{when(n.updated_at)}</span>
          <span>{CATEGORY_LABEL[n.category] ?? n.category}</span>
          {n.source_workflow && <span>from {n.source_workflow.replaceAll("_", " ")}</span>}
        </div>
      </button>
    </div>
  );
}

/** Opening a notification: mark it read, then go to what it is about. */
export function useOpenNotification() {
  const router = useRouter();
  const { operator } = useOperator();
  const { refresh } = useNotify();
  return (n: Notification) => {
    if (operator && !n.read)
      void send("POST", "/notifications/read", { actor: operator, ids: [n.id] })
        .then(refresh)
        .catch(() => {});
    router.push(n.link);
  };
}

/** The bell in the header: unread count and the latest few. */
export function Bell() {
  const { summary, live } = useNotify();
  const { operator } = useOperator();
  const [open, setOpen] = useState(false);
  const [page, setPage] = useState<NotificationPage | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const openNote = useOpenNotification();
  const unread = summary?.unread_notifications ?? 0;
  const ops = summary?.alerts.some((a) => OPERATIONAL.has(a.category) && !a.read) ?? false;

  useEffect(() => {
    if (!open || !operator) return;
    void get<NotificationPage>("/notifications", { operator, limit: 8 })
      .then(setPage)
      .catch(() => {});
  }, [open, operator, summary?.changed, summary?.unread_notifications]);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  return (
    <div className="relative" ref={box}>
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-label={`Notifications, ${unread} unread`}
        className="relative rounded-md border border-line px-2.5 py-1.5 text-gold hover:border-gold/60"
        title={live ? "Live" : "Updates every few seconds"}
      >
        <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9" />
          <path d="M10.3 21a1.94 1.94 0 0 0 3.4 0" />
        </svg>
        {unread > 0 && (
          <span
            className={cx(
              "absolute -right-1.5 -top-1.5 min-w-[1.1rem] rounded-full px-1 text-[10px] font-bold leading-4",
              ops ? "bg-bad text-ink" : "bg-gold text-ink",
            )}
          >
            {unread > 99 ? "99+" : unread}
          </span>
        )}
      </button>
      {open && (
        <div className="absolute right-0 z-50 mt-2 w-[22rem] max-w-[90vw] overflow-hidden rounded-lg border border-line bg-coal shadow-2xl">
          <div className="flex items-center justify-between border-b border-line px-3 py-2 text-xs">
            <span className="text-mute">{unread} unread</span>
            <Link href="/notifications" onClick={() => setOpen(false)} className="text-gold hover:text-gold-hi">
              Notification Center
            </Link>
          </div>
          <div className="max-h-[60vh] overflow-y-auto">
            {!operator ? (
              <p className="p-3 text-sm text-mute">Choose who you are at the bottom of the menu first.</p>
            ) : page && page.items.length === 0 ? (
              <p className="p-3 text-sm text-mute">Nothing new yet.</p>
            ) : (
              page?.items.map((n) => (
                <NotificationRow
                  key={n.id}
                  n={n}
                  compact
                  onOpen={(x) => {
                    setOpen(false);
                    openNote(x);
                  }}
                />
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}

/** Pop-ups only for important things (errors, limits, followed items), never routine work. */
export function Toasts() {
  const { toasts, dismiss } = useNotify();
  const openNote = useOpenNotification();
  useEffect(() => {
    if (!toasts.length) return;
    const last = toasts.at(-1);
    const t = setTimeout(() => last && dismiss(last.id), 12000);
    return () => clearTimeout(t);
  }, [toasts, dismiss]);
  if (!toasts.length) return null;
  return (
    <div className="fixed bottom-4 right-4 z-50 flex w-80 max-w-[92vw] flex-col gap-2" role="status" aria-live="polite">
      {toasts.map((n) => (
        <div
          key={n.id}
          className={cx(
            "rounded-lg border bg-coal p-3 text-sm shadow-2xl",
            OPERATIONAL.has(n.category) ? "border-bad/70" : "border-gold/60",
          )}
        >
          <div className="flex items-start justify-between gap-2">
            <button type="button" className="text-left" onClick={() => (dismiss(n.id), openNote(n))}>
              <div className={cx("font-medium", OPERATIONAL.has(n.category) ? "text-bad" : "text-gold-hi")}>{n.title}</div>
              {n.description && <p className="mt-0.5 line-clamp-3 text-xs text-mute">{n.description}</p>}
            </button>
            <button type="button" aria-label="Dismiss" onClick={() => dismiss(n.id)} className="text-mute hover:text-text">
              ×
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}

/** Unread notifications for one operational section (AI Execution, Budgets), on that page. */
export function SectionNotifications({ section }: { section: string }) {
  const { summary, refresh } = useNotify();
  const { operator } = useOperator();
  const openNote = useOpenNotification();
  const [items, setItems] = useState<Notification[]>([]);
  const n = summary?.counters[section] ?? 0;
  useEffect(() => {
    if (!operator || n === 0) {
      setItems([]);
      return;
    }
    void get<NotificationPage>("/notifications", { operator, show: "unread", limit: 100 })
      .then((p) => setItems(p.items.filter((x) => x.section === section)))
      .catch(() => {});
  }, [operator, n, section, summary?.changed]);
  if (!items.length) return null;
  return (
    <div className="mb-4 overflow-hidden rounded-lg border border-bad/40 bg-coal">
      <div className="flex items-center justify-between border-b border-line px-3 py-2 text-xs">
        <span className="font-semibold uppercase tracking-[0.14em] text-bad">New for you ({items.length})</span>
        <Button
          small
          tone="ghost"
          onClick={() =>
            void send("POST", "/notifications/read", { actor: operator, ids: items.map((i) => i.id) })
              .then(refresh)
              .catch(() => {})
          }
        >
          Mark these read
        </Button>
      </div>
      {items.slice(0, 8).map((x) => (
        <NotificationRow key={x.id} n={x} compact onOpen={openNote} />
      ))}
    </div>
  );
}

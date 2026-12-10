"use client";

import Link from "next/link";
import { createContext, useContext, useEffect, useState } from "react";
import type { Activity } from "@/lib/api";
import { Card, cx, when } from "./ui";

/** One shared poll of /api/activity (run by the Shell) for every indicator on the page. */
export interface ActivityFeed {
  activity: Activity | null;
  error: string | null;
  checkedAt: string | null;
}
export const ActivityContext = createContext<ActivityFeed>({ activity: null, error: null, checkedAt: null });
export const useActivity = () => useContext(ActivityContext);

/** How long ago the last successful check was, ticking every second. */
function useSecondsSince(iso: string | null) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  if (!iso) return null;
  return Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
}

const DOT: Record<string, string> = {
  working: "bg-ok",
  between_steps: "bg-warn",
  idle: "bg-mute",
  offline: "bg-bad",
};

/** A dot and one line: green and pulsing only while an AI call is really in flight. */
export function ActivityDot({
  activity,
  error,
  checkedAt,
  compact = false,
}: {
  activity: Activity | null;
  error: string | null;
  checkedAt: string | null;
  compact?: boolean;
}) {
  const age = useSecondsSince(checkedAt);
  // A check older than 30 s means the page lost the factory: never keep showing "working".
  const stale = age !== null && age > 30;
  // Before the first answer, checkedAt is when the page started asking: show no age line.
  const answered = activity !== null;
  const state = error || stale ? "offline" : activity?.state ?? "idle";
  const text = error
    ? "No answer from factory"
    : stale
      ? "Lost contact with factory"
      : activity
        ? activity.short
        : "Checking…";
  return (
    <Link
      href="/"
      title={activity?.headline ?? text}
      className={cx("flex min-w-0 items-center gap-2", compact ? "text-xs" : "text-sm")}
    >
      <span className="relative flex h-2.5 w-2.5 shrink-0">
        {state === "working" && (
          <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-ok opacity-60" />
        )}
        <span className={cx("relative inline-flex h-2.5 w-2.5 rounded-full", DOT[state])} />
      </span>
      <span className="min-w-0">
        <span className={cx("block truncate", state === "working" ? "text-ok" : state === "offline" ? "text-bad" : "text-text/80")}>
          {text}
        </span>
        {!compact && answered && age !== null && !error && <span className="block text-[11px] text-mute">checked {age}s ago</span>}
      </span>
    </Link>
  );
}

function secs(n: number) {
  if (n < 90) return `${n}s`;
  if (n < 5400) return `${Math.round(n / 60)} min`;
  return `${Math.round(n / 3600)} h`;
}

const MADE_LABEL: Record<string, string> = { ideas: "ideas", artworks: "artworks", images: "images" };

/** The Command Center card: what is running right now, from the ledger of AI calls. */
export function ActivityCard() {
  const { activity, error, checkedAt } = useActivity();
  const a = activity;
  const made = a ? Object.entries(a.made_last_10m).filter(([, n]) => n > 0) : [];
  return (
    <Card title="Working right now?" className="mb-4">
      <ActivityDot activity={a} error={error} checkedAt={checkedAt} />
      {a && !error && (
        <div className="mt-3 space-y-3 text-sm">
          <p className="text-text/90">{a.headline}</p>
          {a.calls.length > 0 && (
            <ul className="space-y-1">
              {a.calls.map((c, i) => (
                <li key={i} className="flex flex-wrap gap-x-3 rounded-md border border-ok/30 bg-ok/5 px-2 py-1">
                  <span className="text-ok">{c.workflow.replaceAll("_", " ")}</span>
                  <span className="text-mute">{c.backend}</span>
                  <span className="text-mute">{c.state === "armed" ? "waiting on AI" : "about to call AI"}</span>
                  <span className="text-mute">{secs(c.seconds)} so far</span>
                  <span className="text-mute">from {c.source}</span>
                </li>
              ))}
            </ul>
          )}
          {a.jobs.length > 0 && (
            <p className="text-mute">
              App jobs running: {a.jobs.map((j) => `${j.kind} (${j.id.slice(0, 8)})`).join(", ")}
            </p>
          )}
          <div className="grid gap-2 text-xs text-mute sm:grid-cols-2">
            <div>
              Last finished AI call:{" "}
              {a.last_call
                ? `${a.last_call.workflow.replaceAll("_", " ")}, ${a.last_call.state}, ${secs(a.last_call.seconds_ago)} ago`
                : "none yet"}
            </div>
            <div>
              Made in the last 10 min:{" "}
              {made.length ? made.map(([k, n]) => `${n} ${MADE_LABEL[k] ?? k}`).join(", ") : "nothing"}
              {a.last_made_at && ` (last ${when(a.last_made_at)})`}
            </div>
          </div>
          {a.limits.length > 0 && (
            <div className="rounded-md border border-warn/50 bg-warn/10 px-2 py-1 text-xs text-warn">
              Limit reached:{" "}
              {a.limits.map((g) => `${g.backend} (${g.reason}${g.until ? `, until ${when(g.until)}` : ""})`).join("; ")}
            </div>
          )}
          <p className="text-[11px] text-mute">
            Green means an AI call is open in the factory's ledger right now, from the app or the command line.
            Amber means a job is between calls. Grey means nothing is running.
          </p>
        </div>
      )}
    </Card>
  );
}

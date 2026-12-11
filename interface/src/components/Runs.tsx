"use client";

import Link from "next/link";
import type { RunSummary } from "@/lib/api";
import { Badge, Empty, when } from "@/components/ui";

export function runTone(s: string) {
  return s === "done" ? "ok" : s === "partial" ? "warn" : s === "queued" || s === "running" ? "gold" : "bad";
}

export function RunList({ runs, empty = "No runs yet." }: { runs: RunSummary[]; empty?: string }) {
  if (runs.length === 0) return <Empty>{empty}</Empty>;
  return (
    <ul className="divide-y divide-line/50 text-sm" data-testid="run-list">
      {runs.map((r) => (
        <li key={r.id} className="flex flex-wrap items-center gap-2 py-1.5">
          <Badge tone={runTone(r.status)}>{r.waiting ? "waiting" : r.status}</Badge>
          <Link href={`/generate?run=${r.id}`} className="text-gold hover:underline">
            {r.action ? r.action.replaceAll("_", " ") : r.output_types.map((t) => t.replaceAll("_", " ")).join(", ")}
          </Link>
          <span className="text-xs text-mute">
            {r.quantity} asked · {r.made} made{r.quarantined ? ` · ${r.quarantined} quarantined` : ""}
            {r.conflicts ? ` · ${r.conflicts} conflict${r.conflicts > 1 ? "s" : ""}` : ""} · {r.exploration}
            {r.preset_name ? ` · preset ${r.preset_name}` : ""} · {r.requested_by} {when(r.created_at)}
          </span>
          {r.waiting && (
            <span className="w-full text-xs text-gold" data-testid="run-waiting">
              {r.waiting}. It starts by itself when that ends.
            </span>
          )}
          {r.failure_reason && (
            <span className="w-full text-xs text-warn" data-testid="run-failure-reason">
              {r.failure_reason}
            </span>
          )}
        </li>
      ))}
    </ul>
  );
}


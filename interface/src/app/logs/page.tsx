"use client";

import { useState } from "react";
import { get, type AuditEntry } from "@/lib/api";
import { useData } from "@/lib/hooks";
import { Button, Card, ErrorBox, Loading, PageHeader, fullTime, input } from "@/components/ui";

export default function Logs() {
  const [before, setBefore] = useState<number | undefined>(undefined);
  const [filter, setFilter] = useState("");
  const l = useData(() => get<AuditEntry[]>("/logs", { limit: 200, before }), [before], 20000);
  const rows = (l.data ?? []).filter(
    (r) => !filter || `${r.actor} ${r.action} ${r.subject ?? ""} ${JSON.stringify(r.details)}`.toLowerCase().includes(filter.toLowerCase()),
  );
  return (
    <div>
      <PageHeader
        title="Activity Log"
        intro="Every change made by a person or the factory: controls, authorizations, settings, reviews and more. Entries cannot be edited."
        actions={<input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Filter" className={input} />}
      />
      <ErrorBox error={l.error} />
      {!l.data ? (
        <Loading />
      ) : (
        <Card>
          <table className="w-full text-left text-sm">
            <thead className="text-[11px] uppercase tracking-wider text-mute">
              <tr>
                <th className="pb-2">When</th>
                <th className="pb-2">Who</th>
                <th className="pb-2">What</th>
                <th className="pb-2">Details</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="border-t border-line/50 align-top">
                  <td className="py-1.5 pr-3 whitespace-nowrap text-xs text-mute">{fullTime(r.at)}</td>
                  <td className="pr-3">{r.actor}</td>
                  <td className="pr-3">
                    <span className="text-gold">{r.action}</span>
                    {r.subject && <div className="max-w-56 truncate text-[11px] text-mute">{r.subject}</div>}
                  </td>
                  <td className="max-w-xl truncate text-xs text-mute" title={JSON.stringify(r.details)}>
                    {JSON.stringify(r.details)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="mt-3 flex gap-2">
            {before && <Button onClick={() => setBefore(undefined)}>Newest</Button>}
            {l.data.length === 200 && <Button onClick={() => setBefore(l.data?.at(-1)?.id)}>Older</Button>}
          </div>
        </Card>
      )}
    </div>
  );
}

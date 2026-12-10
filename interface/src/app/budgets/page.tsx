"use client";

import { SectionNotifications } from "@/components/Notify";
import { useState } from "react";
import { get, send, type Budgets, type S } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Badge, Button, Card, Empty, ErrorBox, Loading, PageHeader, Stat, input } from "@/components/ui";

const money = (v: string | number | null | undefined) => `$${Number(v ?? 0).toFixed(2)}`;

function BudgetRow({ b, onSaved }: { b: S["Budget"]; onSaved: (x: Budgets) => void }) {
  const { operator } = useOperator();
  const act = useAction();
  const [limit, setLimit] = useState(String(Number(b.limit_usd)));
  const [reason, setReason] = useState("");
  const used = Number(b.settled_usd) + Number(b.reserved_usd);
  const share = Number(b.limit_usd) ? Math.min(1, used / Number(b.limit_usd)) : 0;
  return (
    <tr className="border-t border-line/60 align-top">
      <td className="py-2 pr-3">
        <div>{b.scope_kind.replaceAll("_", " ")}</div>
        <div className="text-[11px] text-mute">
          {b.scope_key} {b.category && `· ${b.category.replaceAll("_", " ")}`}
        </div>
      </td>
      <td className="py-2 pr-3">
        {money(b.settled_usd)} settled
        <div className="text-[11px] text-mute">{money(b.reserved_usd)} reserved</div>
        <div className="mt-1 h-1 w-32 rounded bg-coal">
          <div className="h-1 rounded bg-gold" style={{ width: `${share * 100}%` }} />
        </div>
        {Number(b.overrun_usd) > 0 && <Badge tone="bad">overrun {money(b.overrun_usd)}</Badge>}
      </td>
      <td className="py-2 pr-3">
        <input value={limit} onChange={(e) => setLimit(e.target.value)} className={`${input} w-24`} inputMode="decimal" />
      </td>
      <td className="py-2 pr-3">
        <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Why?" className={`${input} w-40`} />
      </td>
      <td className="py-2">
        <Button
          small
          tone="gold"
          disabled={!operator || act.busy || !reason.trim() || Number(limit) === Number(b.limit_usd) || Number.isNaN(Number(limit))}
          onClick={() => act.run(async () => onSaved(await send<Budgets>("PUT", `/budgets/${b.id}`, { actor: operator, limit_usd: limit, reason })))}
        >
          Save
        </Button>
        {act.error && <div className="text-[11px] text-bad">{act.error}</div>}
      </td>
    </tr>
  );
}

export default function BudgetsPage() {
  const b = useData(() => get<Budgets>("/budgets"));
  const d = b.data;
  if (!d) return b.error ? <ErrorBox error={b.error} /> : <Loading />;
  const metered = d.categories.filter((c) => c.counts_toward_ceiling).reduce((a, c) => a + Number(d.settled_30d_by_category[c.name] ?? 0), 0);
  return (
    <div>
      <PageHeader
        title="Budgets"
        intro="Money limits for paid services. Today the factory runs on your Claude and ChatGPT plans, which are limited by the plans' usage windows, not by money."
      />
      <SectionNotifications section="budgets" />
      <div className="grid gap-4 md:grid-cols-3">
        <Stat label="Monthly ceiling" value={money(d.ceiling_usd)} hint="A ceiling, not a target. Change it in Settings." />
        <Stat label="Metered spend, 30 days" value={money(metered)} hint="Paid APIs, images, hosting" />
        <Stat
          label="Uncertain calls"
          value={d.uncertain_operations}
          hint="Calls that may have been charged without a confirmed result"
        />
      </div>

      <Card title="Budget limits" className="mt-4">
        {d.budgets.length === 0 ? (
          <Empty>
            No money budgets exist yet, because no paid service is authorized. They are created when you authorize one, and every
            paid call then reserves money against them before it runs.
          </Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-[11px] uppercase tracking-wider text-mute">
                <tr>
                  <th className="pb-2">Budget</th>
                  <th className="pb-2">Used</th>
                  <th className="pb-2">Limit $</th>
                  <th className="pb-2">Reason</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {d.budgets.map((x) => (
                  <BudgetRow key={`${x.id}-${x.limit_usd}`} b={x} onSaved={b.setData} />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card title="Spending categories" className="mt-4">
        <ul className="space-y-2 text-sm">
          {d.categories.map((c) => (
            <li key={c.name} className="flex flex-wrap items-center gap-2">
              <span className="w-44">{c.name.replaceAll("_", " ")}</span>
              <Badge tone={c.counts_toward_ceiling ? "gold" : "plain"}>{c.counts_toward_ceiling ? "counts toward ceiling" : "outside ceiling"}</Badge>
              <span className="text-xs text-mute">{c.description}</span>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

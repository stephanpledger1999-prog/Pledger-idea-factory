"use client";

import { useState } from "react";
import { get, send, type CreativeMode } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Badge, Button, Card, ErrorBox, Loading, input } from "@/components/ui";

const PRESETS: [string, string][] = [
  ["all", "Everything on"],
  ["art-only", "Art only"],
  ["ideas-only", "Ideas only"],
  ["brands-only", "Brands only"],
];

function Row({ m, busy, onSave }: { m: CreativeMode; busy: boolean; onSave: (fields: Record<string, unknown>) => void }) {
  const [day, setDay] = useState(String(m.daily_limit));
  const [week, setWeek] = useState(String(m.weekly_limit));
  const changed = day !== String(m.daily_limit) || week !== String(m.weekly_limit);
  const num = (v: string) => Math.max(0, Math.floor(Number(v) || 0));
  return (
    <tr className="border-t border-line/50">
      <td className="py-1.5 pr-2">
        <div>{m.name.replaceAll("_", " ")}</div>
        <div className="text-[11px] text-mute">{m.kind}</div>
      </td>
      <td className="pr-2">
        <button
          role="switch"
          aria-checked={m.enabled}
          aria-label={`${m.name} on or off`}
          disabled={busy}
          onClick={() => onSave({ enabled: !m.enabled })}
          className="disabled:opacity-40"
        >
          <Badge tone={m.enabled ? "ok" : "plain"}>{m.enabled ? "on" : "off"}</Badge>
        </button>
      </td>
      <td className="pr-2">
        <input value={day} onChange={(e) => setDay(e.target.value)} inputMode="numeric" className={`${input} w-16`} aria-label={`${m.name} daily cap`} />
      </td>
      <td className="pr-2">
        <input value={week} onChange={(e) => setWeek(e.target.value)} inputMode="numeric" className={`${input} w-16`} aria-label={`${m.name} weekly cap`} />
      </td>
      <td className="pr-2 text-xs text-mute">{m.enabled ? m.allowance : "switched off"}</td>
      <td>
        {changed && (
          <Button small disabled={busy} onClick={() => onSave({ daily_limit: num(day), weekly_limit: num(week) })}>
            Save
          </Button>
        )}
      </td>
    </tr>
  );
}

/** Creative modes: each kind of creative work switched and capped on its own. */
export function ModesCard() {
  const modes = useData(() => get<CreativeMode[]>("/modes"), []);
  const { operator } = useOperator();
  const act = useAction();
  const busy = !operator || act.busy;
  const save = (name: string, fields: Record<string, unknown>) =>
    act.run(async () => modes.setData(await send<CreativeMode[]>("POST", `/modes/${name}`, { actor: operator, ...fields })));
  const preset = (p: string) => act.run(async () => modes.setData(await send<CreativeMode[]>("POST", "/modes-preset", { actor: operator, preset: p })));
  return (
    <Card title="Creative modes">
      <p className="mb-2 text-xs text-mute">
        Switch each kind of creative work on or off and cap it per UTC day and ISO week (0 = no cap of its own; your plan limits still apply). A switched-off
        mode refuses new runs. Nothing runs on a schedule yet.
      </p>
      <div className="mb-3 flex flex-wrap gap-2">
        {PRESETS.map(([p, label]) => (
          <Button key={p} small disabled={busy} onClick={() => void preset(p)}>
            {label}
          </Button>
        ))}
      </div>
      <ErrorBox error={act.error ?? modes.error} />
      {!modes.data ? (
        <Loading />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-[11px] uppercase tracking-[0.12em] text-mute">
                <th className="pb-1 font-normal">Mode</th>
                <th className="pb-1 font-normal">Switch</th>
                <th className="pb-1 font-normal">Per day</th>
                <th className="pb-1 font-normal">Per week</th>
                <th className="pb-1 font-normal">Now</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {modes.data.map((m) => (
                <Row key={`${m.name}-${m.daily_limit}-${m.weekly_limit}`} m={m} busy={busy} onSave={(f) => void save(m.name, f)} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

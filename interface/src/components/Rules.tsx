"use client";

import { useState } from "react";
import { get, send, type RuleView, type TaxonomyView } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { AreaPicker, PickSummary, type Inherited, type Picks } from "@/components/AreaPicker";
import { Badge, Button, ErrorBox, Loading, cx, input, when } from "@/components/ui";

/**
 * Persistent inclusion/exclusion rules for one scope (global, a project, a creative mode or
 * a brand), edited with the three-state area tree. Rules from wider scopes are shown as
 * inherited; a global exclusion always wins over an inclusion here. Removing or suspending
 * a rule never deletes or restores any existing work.
 */
export function RuleEditor({ scope, scopeRef = "", allowInclude = true }: { scope: "global" | "project" | "mode" | "brand"; scopeRef?: string; allowInclude?: boolean }) {
  const { operator } = useOperator();
  const taxonomy = useData(() => get<TaxonomyView>("/taxonomy"), []);
  const all = useData(() => get<RuleView[]>("/rules"), [scope, scopeRef]);
  const act = useAction();
  const [kw, setKw] = useState("");
  const [strength, setStrength] = useState<"strict" | "soft">("strict");
  if (!taxonomy.data || !all.data) return taxonomy.error || all.error ? <ErrorBox error={taxonomy.error ?? all.error} /> : <Loading />;
  const areas = taxonomy.data.areas;
  const mine = all.data.filter((r) => r.scope === scope && r.scope_ref === scopeRef);
  const wider = all.data.filter((r) => r.state === "active" && r.effect === "exclude" && r.area && r.scope === "global");
  const picks: Picks = Object.fromEntries(mine.filter((r) => r.area && r.state === "active").map((r) => [r.area as string, r.effect as "include" | "exclude"]));
  const inherited: Inherited = {};
  if (scope !== "global") {
    for (const r of wider) (inherited[r.area as string] ??= []).push({ via: r.area as string, scope: r.scope_label, strength: r.strength });
  }
  const byArea = new Map(mine.filter((r) => r.area).map((r) => [r.area as string, r]));

  const apply = (next: Picks) =>
    act.run(async () => {
      for (const [area, state] of Object.entries(next)) {
        const cur = byArea.get(area);
        if (!cur || cur.effect !== state || cur.state !== "active") {
          await send("POST", "/rules", { actor: operator, scope, scope_ref: scopeRef, area, effect: state, strength });
        }
      }
      for (const [area, rule] of byArea) {
        if (!(area in next) && rule.state === "active") await send("POST", `/rules/${rule.id}/remove`, { actor: operator });
      }
      await all.reload();
    });
  const addKeyword = (effect: "include" | "exclude") =>
    act.run(async () => {
      await send("POST", "/rules", { actor: operator, scope, scope_ref: scopeRef, keyword: kw.trim(), effect, strength });
      setKw("");
      await all.reload();
    });
  const patch = (id: string, body: Record<string, unknown>) =>
    act.run(async () => {
      await send("PUT", `/rules/${id}`, { actor: operator, ...body });
      await all.reload();
    });
  const remove = (id: string) =>
    act.run(async () => {
      await send("POST", `/rules/${id}/remove`, { actor: operator });
      await all.reload();
    });

  return (
    <div className="space-y-2 text-sm" data-testid={`rules-${scope}`}>
      <ErrorBox error={act.error} />
      <div className="flex flex-wrap items-center gap-2 text-xs text-mute">
        New exclusions are
        <select value={strength} onChange={(e) => setStrength(e.target.value as "strict" | "soft")} className={input} aria-label="Strength">
          <option value="strict">strict: never, checked and quarantined</option>
          <option value="soft">soft: avoid as a main theme</option>
        </select>
        <PickSummary picks={picks} areas={areas} />
      </div>
      <AreaPicker areas={areas} picks={picks} onChange={(n) => void apply(n)} inherited={inherited} allowInclude={allowInclude} />
      <div className="flex flex-wrap items-center gap-2">
        <input value={kw} onChange={(e) => setKw(e.target.value)} maxLength={80} placeholder="Custom keyword or phrase" className={`${input} w-56`} aria-label="Rule keyword" />
        <Button small disabled={!operator || act.busy || kw.trim().length < 2} onClick={() => void addKeyword("exclude")}>
          Exclude keyword
        </Button>
        {allowInclude && scope !== "global" && (
          <Button small disabled={!operator || act.busy || kw.trim().length < 2} onClick={() => void addKeyword("include")}>
            Include keyword
          </Button>
        )}
      </div>
      {mine.length > 0 && (
        <table className="w-full text-xs" data-testid="rule-table">
          <tbody>
            {mine.map((r) => (
              <tr key={r.id} className={cx("border-t border-line/40", r.state === "suspended" && "opacity-60")}>
                <td className={cx("py-1", r.effect === "exclude" ? "text-bad" : "text-ok")}>
                  {r.effect === "exclude" ? "✕" : "✓"} {r.area_name ?? `“${r.keyword}”`}
                  {r.exception && <Badge tone="gold">exception</Badge>}
                </td>
                <td>
                  {r.effect === "exclude" && (
                    <button type="button" className="text-mute hover:text-gold" onClick={() => void patch(r.id, { strength: r.strength === "strict" ? "soft" : "strict" })} disabled={!operator}>
                      {r.strength}
                    </button>
                  )}
                </td>
                <td className="text-mute">
                  {r.created_by} {when(r.updated_at)}
                </td>
                <td className="text-right">
                  {r.state === "active" ? (
                    <Button small tone="ghost" disabled={!operator || act.busy} onClick={() => void patch(r.id, { state: "suspended" })}>
                      Suspend
                    </Button>
                  ) : (
                    <Button small tone="ghost" disabled={!operator || act.busy} onClick={() => void patch(r.id, { state: "active" })}>
                      Resume
                    </Button>
                  )}
                  <Button small tone="ghost" disabled={!operator || act.busy} onClick={() => void remove(r.id)}>
                    Remove
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="text-[11px] text-mute">
        Excluding an area also excludes everything under it, including areas the factory discovers later. Existing work is never deleted by an exclusion.
        {scope !== "global" && " Global exclusions apply here too and can't be overridden."}
      </p>
    </div>
  );
}

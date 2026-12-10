"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { get, send } from "@/lib/api";
import type { EquipmentPick, EquipmentSelection, Overview } from "@/lib/equipment";
import { OWNERSHIP_LABEL } from "@/lib/equipment";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Badge, Button, ErrorBox, cx, input } from "@/components/ui";

export const STRATEGY_HINT: Record<string, string> = {
  none: "Equipment isn't considered (generate without selecting any).",
  individual: "Explore each selected category, type or machine on its own.",
  combined: "Products that need several of the selected processes together.",
  strict: "Only the selected equipment, compatible materials and the supporting processes you allow. Nothing is silently added.",
  current: "Only equipment in My Equipment that a person verified as owned.",
  planned: "Equipment marked as a planned purchase.",
  future: "Equipment you don't own: what would become possible.",
  outsourced: "Equipment of verified partners and suppliers.",
  unrestricted: "The factory discovers equipment and methods on its own (exclusions still apply).",
};

type State = "include" | "exclude";

function cycle(s: State | undefined): State | undefined {
  return s === undefined ? "include" : s === "include" ? "exclude" : undefined;
}

function TriState({ state, onClick, children, title }: { state?: State; onClick: () => void; children: React.ReactNode; title?: string }) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={title}
      aria-pressed={state === "include" ? "true" : state === "exclude" ? "mixed" : "false"}
      className={cx(
        "rounded border px-1.5 py-0.5 text-left text-[11px]",
        state === "include" ? "border-ok/70 bg-ok/10 text-ok" : state === "exclude" ? "border-bad/70 bg-bad/10 text-bad line-through" : "border-line text-mute hover:border-gold/50",
      )}
    >
      {state === "include" ? "✓ " : state === "exclude" ? "✕ " : ""}
      {children}
    </button>
  );
}

/**
 * The Equipment Selection section of the Generation Control Center (ADR 0021). Categories,
 * types, manufacturers and machines cycle neutral → include → exclude. Global, brand, project
 * and mode equipment rules apply on top and win over anything chosen here.
 */
export function EquipmentSelectionEditor({
  value,
  onChange,
  compact,
}: {
  value: EquipmentSelection | null | undefined;
  onChange: (v: EquipmentSelection | null) => void;
  compact?: boolean;
}) {
  const { operator } = useOperator();
  const data = useData(() => get<Overview>("/equipment"), []);
  const act = useAction();
  const [open, setOpen] = useState<string | null>(null);
  const [presetName, setPresetName] = useState("");
  const [modelQ, setModelQ] = useState("");
  const sel: EquipmentSelection = value ?? { strategy: "none", strict: false, plan_manufacturing: true };
  const picks = sel.picks ?? [];
  const pickOf = (kind: EquipmentPick["kind"], ref: string) => picks.find((p) => p.kind === kind && p.ref.toLowerCase() === ref.toLowerCase())?.state as State | undefined;
  const set = (patch: Partial<EquipmentSelection>) => {
    const next = { ...sel, ...patch } as EquipmentSelection;
    onChange(next.strategy === "none" && !(next.picks ?? []).length ? null : next);
  };
  const toggle = (kind: EquipmentPick["kind"], ref: string) => {
    const nextState = cycle(pickOf(kind, ref));
    const rest = picks.filter((p) => !(p.kind === kind && p.ref.toLowerCase() === ref.toLowerCase()));
    const strategy = sel.strategy === "none" && nextState === "include" ? "individual" : sel.strategy;
    set({ strategy, picks: nextState ? [...rest, { kind, ref, state: nextState }] : rest });
  };
  const manufacturers = useMemo(() => [...new Set((data.data?.models ?? []).map((m) => m.manufacturer))].sort((a, b) => a.localeCompare(b)), [data.data]);
  const models = (data.data?.models ?? []).filter((m) => m.status === "active" && (!modelQ || m.name.toLowerCase().includes(modelQ.toLowerCase())));
  const owned = (data.data?.holdings ?? []).filter((h) => h.capability_class === "current" && h.status === "active");
  const ownership = sel.ownership ?? [];
  const toggleOwnership = (o: NonNullable<EquipmentSelection["ownership"]>[number]) =>
    set({ ownership: ownership.includes(o) ? ownership.filter((x) => x !== o) : [...ownership, o] });
  const support = sel.supporting_processes ?? [];
  const savePreset = () =>
    act.run(async () => {
      await send("POST", "/equipment/presets", { actor: operator, name: presetName.trim(), selection: sel });
      await data.reload();
    });

  if (data.error) return <ErrorBox error={data.error} />;
  if (!data.data) return <p className="text-xs text-mute">Loading equipment…</p>;
  const d = data.data;
  const nameOf = (kind: string, ref: string) =>
    kind === "model" ? d.models.find((m) => m.id === ref)?.name ?? ref : kind === "manufacturer" ? ref : d.categories.flatMap((c) => [c, ...c.types]).find((x) => x.slug === ref)?.name ?? ref;

  return (
    <div className="space-y-2" data-testid="equipment-selection">
      <div className="flex flex-wrap items-center gap-2">
        <label className="text-xs text-mute">
          Equipment{" "}
          <select value={sel.strategy ?? "none"} onChange={(e) => set({ strategy: e.target.value as EquipmentSelection["strategy"] })} className={`${input} ml-1`} aria-label="Equipment strategy">
            {d.strategies.map((s) => (
              <option key={s.key} value={s.key}>
                {s.label}
              </option>
            ))}
          </select>
        </label>
        <select
          value=""
          onChange={(e) => {
            const p = d.presets.find((x) => x.id === e.target.value);
            if (p) onChange({ ...p.selection, preset_id: p.id });
          }}
          className={input}
          aria-label="Equipment preset"
        >
          <option value="">Load equipment preset…</option>
          {d.presets.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
        <span className="text-[11px] text-mute">{STRATEGY_HINT[sel.strategy ?? "none"]}</span>
      </div>
      {sel.strategy === "current" && owned.length === 0 && (
        <p className="rounded border border-warn/60 px-2 py-1 text-[11px] text-warn">
          Nothing is in My Equipment as owned and verified, so an owned-only run is blocked.{" "}
          <Link href="/equipment" className="text-gold hover:underline">
            Add your equipment
          </Link>
        </p>
      )}

      {picks.length > 0 && (
        <div className="flex flex-wrap gap-1 text-[11px]">
          {picks.map((p) => (
            <span key={`${p.kind}:${p.ref}`} className={cx("rounded border px-1.5 py-0.5", p.state === "exclude" ? "border-bad/50 text-bad" : "border-ok/50 text-ok")}>
              {p.state === "exclude" ? "−" : "+"} {nameOf(p.kind, p.ref)} <span className="text-mute">({p.kind})</span>
              <button type="button" className="ml-1 text-mute hover:text-bad" aria-label={`Remove ${nameOf(p.kind, p.ref)}`} onClick={() => set({ picks: picks.filter((x) => x !== p) })}>
                ×
              </button>
            </span>
          ))}
        </div>
      )}

      <div className={cx("overflow-auto rounded border border-line/60 p-2", compact ? "max-h-48" : "max-h-72")}>
        <div className="space-y-1">
          {d.categories.map((c) => (
            <div key={c.slug}>
              <div className="flex items-center gap-1">
                <button type="button" className="w-4 text-mute" onClick={() => setOpen(open === c.slug ? null : c.slug)} aria-label={`Show ${c.name} types`} aria-expanded={open === c.slug}>
                  {open === c.slug ? "▾" : "▸"}
                </button>
                <TriState state={pickOf("category", c.slug)} onClick={() => toggle("category", c.slug)}>
                  {c.name}
                </TriState>
              </div>
              {open === c.slug && (
                <div className="ml-5 mt-1 flex flex-wrap gap-1">
                  {c.types.map((t) => (
                    <TriState key={t.slug} state={pickOf("type", t.slug)} onClick={() => toggle("type", t.slug)} title={t.models ? `${t.models} machine(s) in the library` : "no machines in the library yet"}>
                      {t.name}
                      {t.origin === "discovered" ? " (discovered)" : ""}
                    </TriState>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      </div>

      <details className="text-xs">
        <summary className="cursor-pointer text-gold">Manufacturers and machines</summary>
        <div className="mt-1 flex flex-wrap gap-1">
          {manufacturers.map((m) => (
            <TriState key={m} state={pickOf("manufacturer", m)} onClick={() => toggle("manufacturer", m)}>
              {m}
            </TriState>
          ))}
        </div>
        <input value={modelQ} onChange={(e) => setModelQ(e.target.value)} placeholder="Find a machine" className={`${input} mt-2 w-56 py-0.5`} aria-label="Find a machine" />
        <div className="mt-1 flex flex-wrap gap-1">
          {models.slice(0, 40).map((m) => (
            <TriState key={m.id} state={pickOf("model", m.id)} onClick={() => toggle("model", m.id)} title={`${m.type_name} · ${OWNERSHIP_LABEL[m.ownership]}`}>
              {m.name}
              {m.ownership !== "registry" ? ` · ${OWNERSHIP_LABEL[m.ownership]}` : ""}
            </TriState>
          ))}
        </div>
      </details>

      <details className="text-xs">
        <summary className="cursor-pointer text-gold">Ownership, strictness and supporting processes</summary>
        <div className="mt-1 flex flex-wrap items-center gap-3 text-mute">
          <span>Keep only:</span>
          {(["owned", "planned", "future", "outsourced", "registry"] as const).map((o) => (
            <label key={o}>
              <input type="checkbox" checked={ownership.includes(o)} onChange={() => toggleOwnership(o)} /> {o === "registry" ? "not owned" : o}
            </label>
          ))}
        </div>
        <label className="mt-1 block text-mute">
          <input type="checkbox" checked={sel.strict ?? false} onChange={(e) => set({ strict: e.target.checked })} /> Strict compatibility: only the selection; concepts that need anything else are
          held, never silently given more equipment
        </label>
        <label className="mt-1 block text-mute">
          <input type="checkbox" checked={sel.plan_manufacturing ?? true} onChange={(e) => set({ plan_manufacturing: e.target.checked })} /> Draft and check a manufacturing plan for
          every concept (one extra AI call per 6 concepts)
        </label>
        <div className="mt-1 text-mute">Authorized supporting processes (used even in strict mode):</div>
        <div className="mt-1 flex flex-wrap gap-1">
          {d.processes.map((p) => (
            <TriState key={p.slug} state={support.includes(p.slug) ? "include" : undefined} onClick={() => set({ supporting_processes: support.includes(p.slug) ? support.filter((x) => x !== p.slug) : [...support, p.slug].slice(0, 12) })}>
              {p.name}
            </TriState>
          ))}
        </div>
      </details>

      <div className="flex flex-wrap items-center gap-2">
        <input value={presetName} onChange={(e) => setPresetName(e.target.value)} placeholder="Name this equipment selection" maxLength={80} className={`${input} w-48 py-0.5 text-xs`} aria-label="Equipment selection name" />
        <Button small disabled={!operator || act.busy || presetName.trim().length < 2 || !value} onClick={() => void savePreset()}>
          Save equipment preset
        </Button>
        <Badge>Global equipment exclusions always win</Badge>
        <Link href="/equipment" className="text-[11px] text-gold hover:underline">
          Equipment registry
        </Link>
      </div>
      <ErrorBox error={act.error} />
    </div>
  );
}

/** The resolved equipment a preview or run will use, with conflicts. */
export function EquipmentPreview({ eq }: { eq: Record<string, unknown> | undefined }) {
  if (!eq || !eq.active) return null;
  const units = (eq.units ?? []) as { key: string; name: string; kind: string; ownership: string }[];
  const restrictions = (eq.restrictions ?? []) as { scope: string; types: string[]; models: string[] }[];
  const notes = (eq.notes ?? []) as string[];
  return (
    <div className="mt-1 text-mute" data-testid="equipment-preview">
      Equipment ({String(eq.strategy)}
      {eq.strict ? ", strict" : ""}):{" "}
      {units.length ? units.map((u) => `${u.name} [${OWNERSHIP_LABEL[u.ownership] ?? u.ownership}]`).join(", ") : "the factory chooses"}
      {restrictions.map((r) => (
        <div key={r.scope} className="text-[11px]">
          Restricted by {r.scope} rules to {r.types.length} type(s){r.models.length ? ` and ${r.models.length} machine(s)` : ""}.
        </div>
      ))}
      {notes.map((n, i) => (
        <div key={i} className="text-[11px]">
          {n}
        </div>
      ))}
    </div>
  );
}

/**
 * Equipment preferences and restrictions of a brand or project. Including equipment
 * categories or types in its rules (the Equipment branch of the area tree above) restricts
 * every run for it to that equipment; excluding them removes it. Machines and manufacturers
 * are set here. Rules are kept and can be changed at any time.
 */
export function EquipmentRestrictions({ scope, scopeRef }: { scope: "brand" | "project"; scopeRef: string }) {
  const { operator } = useOperator();
  const data = useData(() => get<Overview>("/equipment"), [scopeRef]);
  const act = useAction();
  const [modelId, setModelId] = useState("");
  const [maker, setMaker] = useState("");
  if (!data.data) return data.error ? <ErrorBox error={data.error} /> : null;
  const mine = data.data.rules.filter((r) => r.scope === scope && r.scope_ref === scopeRef);
  const add = (effect: "include" | "exclude") =>
    act.run(async () => {
      await send("POST", "/equipment/rules", { actor: operator, scope, scope_ref: scopeRef, effect, model_id: modelId || null, manufacturer: modelId ? null : maker || null });
      await data.reload();
    });
  const remove = (id: string) =>
    act.run(async () => {
      await send("POST", `/equipment/rules/${id}/remove`, { actor: operator });
      await data.reload();
    });
  return (
    <div className="space-y-2 text-xs" data-testid="equipment-restrictions">
      <p className="text-mute">
        Restrict this {scope} to equipment by including categories or types under <span className="text-text">Equipment</span> in its rules (for example DTF printing, heat transfer and embroidery);
        excluded equipment is never used. Machines and manufacturers:
      </p>
      <div className="flex flex-wrap gap-2">
        <select value={modelId} onChange={(e) => setModelId(e.target.value)} className={input} aria-label="Machine">
          <option value="">A machine…</option>
          {data.data.models.map((m) => (
            <option key={m.id} value={m.id}>
              {m.name}
            </option>
          ))}
        </select>
        <select value={maker} onChange={(e) => setMaker(e.target.value)} disabled={!!modelId} className={input} aria-label="Manufacturer">
          <option value="">…or a manufacturer</option>
          {[...new Set(data.data.models.map((m) => m.manufacturer))].sort((a, b) => a.localeCompare(b)).map((m) => (
            <option key={m}>{m}</option>
          ))}
        </select>
        <Button small disabled={!operator || act.busy || (!modelId && !maker)} onClick={() => void add("include")}>
          Only use / prefer
        </Button>
        <Button small tone="danger" disabled={!operator || act.busy || (!modelId && !maker)} onClick={() => void add("exclude")}>
          Never use
        </Button>
      </div>
      <ErrorBox error={act.error} />
      {mine.length > 0 && (
        <ul className="space-y-1">
          {mine.map((r) => (
            <li key={r.id}>
              <Badge tone={r.effect === "exclude" ? "bad" : "ok"}>{r.effect === "exclude" ? "never" : "only"}</Badge> {r.model_name ?? r.manufacturer}
              <Button small tone="ghost" disabled={!operator || act.busy} onClick={() => void remove(r.id)}>
                Remove
              </Button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

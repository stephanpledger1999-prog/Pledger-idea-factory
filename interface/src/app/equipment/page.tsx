"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { get, send, type GenConfig } from "@/lib/api";
import {
  EVIDENCE_LABEL,
  EVIDENCE_TONE,
  OWNERSHIP_LABEL,
  specText,
  type EqModel,
  type Evidence,
  type Holding,
  type MaterialRule,
  type ModelDetail,
  type Opportunity,
  type Overview,
  type Spec,
} from "@/lib/equipment";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { GenerationControl } from "@/components/GenerationControl";
import { Badge, Button, Card, Empty, ErrorBox, Loading, PageHeader, Stat, cx, input, when } from "@/components/ui";

const TABS = [
  ["mine", "My Equipment"],
  ["library", "Equipment Library"],
  ["categories", "Categories"],
  ["compat", "Processes & materials"],
  ["compare", "Compare"],
  ["opportunities", "Opportunity reports"],
  ["research", "Research"],
  ["rules", "Rules & presets"],
] as const;
type Tab = (typeof TABS)[number][0];

const CLASSES: Holding["capability_class"][] = ["current", "planned", "future_experimental", "outsourced"];

function EvidenceBadge({ e }: { e: Evidence | string | undefined }) {
  const ev = (e ?? "unknown") as Evidence;
  return <Badge tone={EVIDENCE_TONE[ev] ?? "plain"}>{EVIDENCE_LABEL[ev] ?? ev}</Badge>;
}

function SpecValue({ s }: { s: Spec | null | undefined }) {
  return (
    <span>
      <span className="text-text">{specText(s)}</span> <EvidenceBadge e={s?.evidence} />
      {s?.source && (
        <a href={s.source} target="_blank" rel="noreferrer" className="ml-1 text-[11px] text-gold hover:underline">
          source
        </a>
      )}
      {s?.verified_by && <span className="ml-1 text-[11px] text-mute">by {s.verified_by}</span>}
    </span>
  );
}

/** Generation configs for the contextual actions on a machine, type or category. */
function actionConfig(kind: "model" | "type" | "category", ref: string, what: string, owned: Holding[]): GenConfig {
  const pick = { kind, ref, state: "include" as const };
  const base = { strict: false, plan_manufacturing: true };
  switch (what) {
    case "ideas":
      return { output_types: ["ideas"], quantity: 6, equipment: { ...base, strategy: "individual", picks: [pick] } };
    case "artwork":
      return { output_types: ["artwork"], quantity: 3, equipment: { ...base, strategy: "individual", picks: [pick] } };
    case "collection":
      return { output_types: ["collections"], quantity: 4, equipment: { ...base, strategy: "individual", picks: [pick] } };
    case "opportunities":
      return { output_types: ["business_opportunities"], quantity: 6, equipment: { ...base, strategy: "future", picks: [pick] } };
    case "combine": {
      const others = owned.filter((h) => h.capability_class === "current").map((h) => (h.model_id ? { kind: "model" as const, ref: h.model_id, state: "include" as const } : { kind: "type" as const, ref: h.type, state: "include" as const }));
      // One pick per machine or type, even with several holdings of the same one.
      const picks = [pick, ...others].filter((p, i, all) => all.findIndex((q) => q.kind === p.kind && q.ref === p.ref) === i);
      return { output_types: ["product_concepts"], quantity: 6, equipment: { ...base, strategy: "combined", picks } };
    }
    default:
      return { output_types: ["ideas"], quantity: 12, exploration: "experimental", equipment: { ...base, strategy: "individual", picks: [pick] } };
  }
}

function Explore({ kind, refId, owned, label }: { kind: "model" | "type" | "category"; refId: string; owned: Holding[]; label: string }) {
  const [what, setWhat] = useState<string | null>(null);
  const actions: [string, string][] = [
    ["ideas", "Generate ideas"],
    ["artwork", "Generate artwork"],
    ["collection", "Generate a collection"],
    ["opportunities", "Find opportunities"],
    ["combine", "Combine with my equipment"],
    ["everything", "Explore everything"],
  ];
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-1">
        {actions.map(([k, l]) => (
          <Button key={k} small tone={what === k ? "gold" : "plain"} onClick={() => setWhat(what === k ? null : k)}>
            {l}
          </Button>
        ))}
      </div>
      {what && (
        <div className="rounded-md border border-gold/30 p-2">
          <GenerationControl key={`${refId}-${what}`} initial={actionConfig(kind, refId, what, owned)} compact title={`${label}: ${actions.find((a) => a[0] === what)?.[1]}`} />
        </div>
      )}
    </div>
  );
}

function OpportunityView({ o }: { o: Opportunity }) {
  return (
    <div className="space-y-2 text-xs" data-testid="opportunity">
      <div className="grid gap-2 sm:grid-cols-4">
        <Stat label="Ideas it unlocks" value={o.ideas_unlocked.length} hint="every other required machine is owned" />
        <Stat label="Ideas that need it" value={o.ideas_requiring.length} />
        <Stat label="Artwork usable" value={o.artwork.length} />
        <Stat label="Brands" value={o.brands.length} />
      </div>
      <p className="text-mute">
        Acquisition: <SpecValue s={o.acquisition_cost} /> · Operating costs: <SpecValue s={o.operating_costs} /> · Capacity: <SpecValue s={o.production_capacity} />
      </p>
      <p className="text-mute">
        Versatility: {o.versatility.processes} processes, {o.versatility.compatible_materials} compatible materials · Margin (speculative):{" "}
        {o.profitability.value === null || o.profitability.value === undefined ? "unknown" : String(JSON.stringify(o.profitability.value))} <EvidenceBadge e={o.profitability.evidence} /> · Outsourcing savings: unknown ({o.outsourcing_savings.note})
      </p>
      {Object.keys(o.markets).length > 0 && <p className="text-mute">Markets: {Object.entries(o.markets).map(([k, v]) => `${k} (${v})`).join(", ")}</p>}
      {o.complementary.length > 0 && (
        <p className="text-mute">
          Works with: {o.complementary.map((c) => `${c.process.replaceAll("_", " ")}${c.owned.length ? ` (owned: ${c.owned.join(", ")})` : ""}`).join("; ")}
        </p>
      )}
      {o.ideas_unlocked.length > 0 && (
        <ul className="list-disc pl-4">
          {o.ideas_unlocked.slice(0, 8).map((i) => (
            <li key={i.idea_id}>
              <Link href={`/ideas/view?id=${i.idea_id}`} className="text-gold hover:underline">
                {i.title}
              </Link>{" "}
              <Badge>{i.status.replaceAll("_", " ")}</Badge>
            </li>
          ))}
        </ul>
      )}
      <p className="text-[11px] text-warn">{o.demand}</p>
      <p className="text-[11px] text-mute">Score {o.score}: {o.score_basis}</p>
    </div>
  );
}

function SpecEditor({ detail, fields, onSaved }: { detail: ModelDetail; fields: { key: string; label: string }[]; onSaved: (d: ModelDetail) => void }) {
  const { operator } = useOperator();
  const act = useAction();
  const [field, setField] = useState(fields[0]?.key ?? "working_area");
  const [value, setValue] = useState("");
  const [evidence, setEvidence] = useState<Evidence>("sourced");
  const [source, setSource] = useState("");
  useEffect(() => {
    const s = detail.specs[field];
    setValue(s ? specText(s) : "");
    setSource(s?.source ?? "");
  }, [field, detail.id]);
  const save = () =>
    act.run(async () => {
      onSaved(
        await send<ModelDetail>("PUT", `/equipment/models/${detail.id}/specs`, {
          actor: operator,
          // Unchanged text keeps the stored structured value (e.g. a working area), so
          // verifying a specification doesn't turn it into a display string.
          changes: { [field]: { value: detail.specs[field] && value === specText(detail.specs[field]) ? detail.specs[field]!.value : value, evidence, source: source || null } },
        }),
      );
    });
  return (
    <div className="flex flex-wrap items-end gap-2 text-xs">
      <select value={field} onChange={(e) => setField(e.target.value)} className={input} aria-label="Specification">
        {fields.map((f) => (
          <option key={f.key} value={f.key}>
            {f.label}
          </option>
        ))}
      </select>
      <input value={value} onChange={(e) => setValue(e.target.value)} placeholder="Value" className={`${input} w-56`} aria-label="Value" />
      <select value={evidence} onChange={(e) => setEvidence(e.target.value as Evidence)} className={input} aria-label="Evidence">
        {(["verified", "sourced", "estimate", "assumption", "unknown"] as Evidence[]).map((e) => (
          <option key={e} value={e}>
            {EVIDENCE_LABEL[e]}
          </option>
        ))}
      </select>
      <input value={source} onChange={(e) => setSource(e.target.value)} placeholder="Source URL" className={`${input} w-56`} aria-label="Source URL" />
      <Button small disabled={!operator || act.busy || !value.trim()} onClick={() => void save()}>
        Save
      </Button>
      <span className="text-[11px] text-mute">&quot;Verified&quot; is recorded under your name.</span>
      <ErrorBox error={act.error} />
    </div>
  );
}

function ModelPanel({ id, ov, onChanged }: { id: string; ov: Overview; onChanged: () => void }) {
  const { operator } = useOperator();
  const detail = useData(() => get<ModelDetail>(`/equipment/models/${id}`), [id]);
  const act = useAction();
  if (!detail.data) return detail.error ? <ErrorBox error={detail.error} /> : <Loading />;
  const d = detail.data;
  const labels = Object.fromEntries(ov.spec_fields.map((f) => [f.key, f.label]));
  const setStatus = (status: string) =>
    act.run(async () => {
      detail.setData(await send<ModelDetail>("POST", `/equipment/models/${id}/status`, { actor: operator, status }));
      onChanged();
    });
  return (
    <div className="space-y-3" data-testid="model-panel">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-lg text-text">{d.name}</h3>
        <Badge tone={d.ownership === "registry" ? "plain" : "ok"}>{OWNERSHIP_LABEL[d.ownership]}</Badge>
        <Badge>{d.type_name}</Badge>
        {d.status !== "active" && <Badge tone="warn">{d.status}</Badge>}
        {d.status === "proposed" && (
          <Button small disabled={!operator || act.busy} onClick={() => void setStatus("active")}>
            Accept into the library (stays unverified)
          </Button>
        )}
        {d.status === "active" && (
          <Button small tone="ghost" disabled={!operator || act.busy} onClick={() => void setStatus("retired")}>
            Retire
          </Button>
        )}
      </div>
      {d.summary && <p className="text-xs text-mute">{d.summary}</p>}
      <ErrorBox error={act.error} />
      <table className="w-full text-xs">
        <tbody>
          {Object.entries(d.specs).map(([k, s]) => (
            <tr key={k} className="border-t border-line/40 align-top">
              <td className="w-48 py-1 text-mute">{labels[k] ?? k.replaceAll("_", " ")}</td>
              <td className="py-1">
                <SpecValue s={s} />
                {s.note && <div className="text-[11px] text-mute">{s.note}</div>}
              </td>
            </tr>
          ))}
          <tr className="border-t border-line/40">
            <td className="py-1 text-mute">Processes</td>
            <td className="py-1">{d.processes.map((p) => ov.processes.find((x) => x.slug === p)?.name ?? p).join(", ") || "from its type"}</td>
          </tr>
        </tbody>
      </table>
      {d.documentation.length > 0 && (
        <p className="text-xs">
          Documentation:{" "}
          {d.documentation.map((doc, i) =>
            doc.url ? (
              <a key={i} href={doc.url} target="_blank" rel="noreferrer" className="mr-2 text-gold hover:underline">
                {doc.title}
              </a>
            ) : (
              <span key={i} className="mr-2 text-mute">
                {doc.title}
              </span>
            ),
          )}
        </p>
      )}
      <details className="text-xs">
        <summary className="cursor-pointer text-gold">Edit or verify a specification</summary>
        <div className="mt-2">
          <SpecEditor detail={d} fields={ov.spec_fields} onSaved={(n) => detail.setData(n)} />
        </div>
      </details>
      <details className="text-xs" open>
        <summary className="cursor-pointer text-gold">Materials ({d.material_rules.length} rules)</summary>
        <ul className="mt-1 space-y-0.5">
          {d.material_rules.map((r) => (
            <li key={r.id}>
              <Badge tone={r.verdict === "prohibited" || r.verdict === "incompatible" ? "bad" : r.verdict === "conditional" ? "warn" : "ok"}>{r.verdict}</Badge> {r.material}: {r.reason}{" "}
              <EvidenceBadge e={r.evidence} />
            </li>
          ))}
        </ul>
      </details>
      <div className="grid gap-3 md:grid-cols-3 text-xs">
        <div>
          <div className="text-gold">Related ideas</div>
          {d.related.ideas.length === 0 ? (
            <p className="text-mute">None yet.</p>
          ) : (
            d.related.ideas.slice(0, 12).map((i) => (
              <div key={i.id}>
                <Link href={`/ideas/view?id=${i.id}`} className="hover:text-gold">
                  {i.title}
                </Link>{" "}
                <span className="text-mute">
                  ({i.role}, {i.fit})
                </span>
              </div>
            ))
          )}
        </div>
        <div>
          <div className="text-gold">Related artwork</div>
          {d.related.artwork.length === 0 ? (
            <p className="text-mute">None yet.</p>
          ) : (
            d.related.artwork.slice(0, 12).map((a) => (
              <div key={a.id}>
                <Link href={`/artwork?id=${a.id}`} className="hover:text-gold">
                  {a.title}
                </Link>{" "}
                <span className="text-mute">({a.level.replaceAll("_", " ")})</span>
              </div>
            ))
          )}
        </div>
        <div>
          <div className="text-gold">Related brands</div>
          {d.related.brands.length === 0 ? (
            <p className="text-mute">None yet.</p>
          ) : (
            d.related.brands.map((b) => (
              <div key={b.id}>
                <Link href={`/brands?id=${b.id}`} className="hover:text-gold">
                  {b.name}
                </Link>
              </div>
            ))
          )}
        </div>
      </div>
      <Card title="If you bought it">
        <OpportunityView o={d.opportunity} />
      </Card>
      <Card title="Use this machine">
        <Explore kind="model" refId={d.id} owned={ov.holdings} label={d.name} />
      </Card>
      {d.history.length > 0 && (
        <details className="text-[11px] text-mute">
          <summary className="cursor-pointer text-gold">Change history</summary>
          {d.history.map((h, i) => (
            <div key={i}>
              {when(h.at)} {h.by}: {h.field} → {specText(h.new)} ({h.new?.evidence ?? "removed"})
            </div>
          ))}
        </details>
      )}
    </div>
  );
}

function HoldingForm({ ov, onSaved, initialModel }: { ov: Overview; onSaved: (o: Overview) => void; initialModel?: string }) {
  const { operator } = useOperator();
  const act = useAction();
  const [modelId, setModelId] = useState(initialModel ?? "");
  const [type, setType] = useState("");
  const [label, setLabel] = useState("");
  const [cls, setCls] = useState<Holding["capability_class"]>("planned");
  const [verified, setVerified] = useState(false);
  const [supplierVerified, setSupplierVerified] = useState(false);
  const [supplier, setSupplier] = useState("");
  const [price, setPrice] = useState("");
  const types = ov.categories.flatMap((c) => c.types.map((t) => ({ ...t, category: c.name })));
  const save = () =>
    act.run(async () => {
      const m = ov.models.find((x) => x.id === modelId);
      onSaved(
        await send<Overview>("POST", "/equipment/inventory", {
          actor: operator,
          model_id: modelId || null,
          type: modelId ? null : type || null,
          label: label.trim() || m?.name || types.find((t) => t.slug === type)?.name || "",
          capability_class: cls,
          verified,
          supplier: supplier.trim() || null,
          supplier_verified: cls === "outsourced" && supplierVerified,
          purchase_price: price ? Number(price) : null,
          price_evidence: price ? "verified" : null,
        }),
      );
      setLabel("");
      setVerified(false);
      setSupplierVerified(false);
    });
  return (
    <div className="grid gap-2 text-xs md:grid-cols-3" data-testid="holding-form">
      <select value={modelId} onChange={(e) => setModelId(e.target.value)} className={input} aria-label="Machine">
        <option value="">A machine from the library…</option>
        {ov.models
          .filter((m) => m.status === "active")
          .map((m) => (
            <option key={m.id} value={m.id}>
              {m.name}
            </option>
          ))}
      </select>
      <select value={type} onChange={(e) => setType(e.target.value)} disabled={!!modelId} className={input} aria-label="Or an equipment type">
        <option value="">…or just an equipment type</option>
        {types.map((t) => (
          <option key={t.slug} value={t.slug}>
            {t.category}: {t.name}
          </option>
        ))}
      </select>
      <input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Your name for it (optional)" className={input} aria-label="Label" />
      <select value={cls} onChange={(e) => setCls(e.target.value as Holding["capability_class"])} className={input} aria-label="Capability class">
        {CLASSES.map((c) => (
          <option key={c} value={c}>
            {OWNERSHIP_LABEL[c]}
          </option>
        ))}
      </select>
      {cls === "outsourced" && <input value={supplier} onChange={(e) => setSupplier(e.target.value)} placeholder="Supplier or partner (required)" className={input} aria-label="Supplier" />}
      <input value={price} onChange={(e) => setPrice(e.target.value.replace(/[^0-9.]/g, ""))} placeholder="Price paid or quoted (optional)" className={input} aria-label="Price" />
      <label className="flex items-center gap-1 text-mute md:col-span-2">
        <input type="checkbox" checked={verified} onChange={(e) => setVerified(e.target.checked)} />
        {cls === "current" ? "I checked that we own this machine and it works (required for owned)" : "I checked this information"}
      </label>
      {cls === "outsourced" && (
        <label className="flex items-center gap-1 text-mute md:col-span-2">
          <input type="checkbox" checked={supplierVerified} onChange={(e) => setSupplierVerified(e.target.checked)} />
          I confirmed this supplier can do the work (needed before outsourced production)
        </label>
      )}
      <Button small tone="gold" disabled={!operator || act.busy || (!modelId && !type) || (cls === "current" && !verified) || (cls === "outsourced" && !supplier.trim())} onClick={() => void save()}>
        Add to My Equipment
      </Button>
      <ErrorBox error={act.error} />
    </div>
  );
}

function MyEquipment({ ov, setOv, open }: { ov: Overview; setOv: (o: Overview) => void; open: (id: string) => void }) {
  const { operator } = useOperator();
  const act = useAction();
  const remove = (id: string) => act.run(async () => setOv(await send<Overview>("POST", `/equipment/inventory/${id}/remove`, { actor: operator })));
  return (
    <div className="space-y-4">
      <Card title="Add equipment">
        <p className="mb-2 text-xs text-mute">Nothing is assumed owned. Only a person can add equipment here, and owned equipment must be confirmed.</p>
        <HoldingForm ov={ov} onSaved={setOv} />
      </Card>
      {CLASSES.map((c) => {
        const list = ov.holdings.filter((h) => h.capability_class === c);
        return (
          <Card key={c} title={`${OWNERSHIP_LABEL[c]} (${list.length})`}>
            {list.length === 0 ? (
              <p className="text-xs text-mute">None.</p>
            ) : (
              <ul className="space-y-1 text-sm">
                {list.map((h) => (
                  <li key={h.id} className="flex flex-wrap items-center gap-2">
                    {h.model_id ? (
                      <button type="button" className="text-text hover:text-gold" onClick={() => open(h.model_id as string)}>
                        {h.label}
                      </button>
                    ) : (
                      <span className="text-text">{h.label}</span>
                    )}
                    <Badge>{h.type_name}</Badge>
                    {h.verified_by && <Badge tone="ok">verified by {h.verified_by}</Badge>}
                    {h.supplier && <Badge>{h.supplier}</Badge>}
                    {h.purchase_price !== null && <span className="text-xs text-mute">${h.purchase_price}</span>}
                    <Button small tone="ghost" disabled={!operator || act.busy} onClick={() => void remove(h.id)}>
                      Remove
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        );
      })}
      <ErrorBox error={act.error} />
    </div>
  );
}

function Library({ ov, open }: { ov: Overview; open: (id: string) => void }) {
  const [q, setQ] = useState("");
  const [cat, setCat] = useState("");
  const [own, setOwn] = useState("");
  const list = ov.models.filter(
    (m) => (!q || `${m.name} ${m.type_name}`.toLowerCase().includes(q.toLowerCase())) && (!cat || m.category === cat) && (!own || m.ownership === own),
  );
  return (
    <Card title={`Equipment Library (${ov.models.length})`}>
      <div className="mb-2 flex flex-wrap gap-2 text-xs">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search machines" className={input} aria-label="Search machines" />
        <select value={cat} onChange={(e) => setCat(e.target.value)} className={input} aria-label="Category">
          <option value="">All categories</option>
          {ov.categories.map((c) => (
            <option key={c.slug} value={c.slug}>
              {c.name}
            </option>
          ))}
        </select>
        <select value={own} onChange={(e) => setOwn(e.target.value)} className={input} aria-label="Ownership">
          <option value="">Any ownership</option>
          {Object.entries(OWNERSHIP_LABEL).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
      </div>
      <table className="w-full text-xs">
        <thead className="text-left text-mute">
          <tr>
            <th className="py-1">Machine</th>
            <th>Type</th>
            <th>Price</th>
            <th>Evidence</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          {list.map((m) => (
            <tr key={m.id} className="border-t border-line/40">
              <td className="py-1">
                <button type="button" className="text-text hover:text-gold" onClick={() => open(m.id)}>
                  {m.name}
                </button>
              </td>
              <td className="text-mute">
                {m.category_name} › {m.type_name}
              </td>
              <td>{m.price ? <SpecValue s={m.price} /> : <span className="text-mute">unknown</span>}</td>
              <td className="text-mute">
                {Object.entries(m.evidence)
                  .map(([k, v]) => `${v} ${EVIDENCE_LABEL[k as Evidence] ?? k}`)
                  .join(", ")}
              </td>
              <td>
                <Badge tone={m.ownership === "registry" ? "plain" : "ok"}>{OWNERSHIP_LABEL[m.ownership]}</Badge> {m.status !== "active" && <Badge tone="warn">{m.status}</Badge>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

function Categories({ ov }: { ov: Overview }) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <Card title={`Categories (${ov.categories.length})`}>
      <p className="mb-2 text-xs text-mute">
        Categories and types live in the same taxonomy as creative areas, so excluding a category excludes every type under it. Types the factory discovers are marked and can be renamed or retired on the{" "}
        <Link href="/themes" className="text-gold hover:underline">
          Categories
        </Link>{" "}
        page.
      </p>
      <ul className="space-y-1 text-sm">
        {ov.categories.map((c) => (
          <li key={c.slug}>
            <button type="button" onClick={() => setOpen(open === c.slug ? null : c.slug)} className="text-text hover:text-gold" aria-expanded={open === c.slug}>
              {open === c.slug ? "▾" : "▸"} {c.name} <span className="text-xs text-mute">({c.types.length} types)</span>
            </button>
            {open === c.slug && (
              <div className="ml-4 mt-1 space-y-2">
                {c.types.map((t) => (
                  <div key={t.slug} className="text-xs">
                    <span className="text-text">{t.name}</span> {t.origin === "discovered" && <Badge tone="warn">discovered</Badge>}{" "}
                    <span className="text-mute">
                      {t.models} machine(s) · {t.processes.map((p) => ov.processes.find((x) => x.slug === p)?.name ?? p).join(", ")}
                    </span>
                  </div>
                ))}
                <Explore kind="category" refId={c.slug} owned={ov.holdings} label={c.name} />
              </div>
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Compatibility({ ov }: { ov: Overview }) {
  const { operator } = useOperator();
  const [process, setProcess] = useState("");
  const [material, setMaterial] = useState("");
  const rules = useData(() => get<{ rules: MaterialRule[] }>("/equipment/compatibility", { process: process || undefined, material: material || undefined }), [process, material]);
  const act = useAction();
  const verify = (id: string) => act.run(async () => rules.setData(await send<{ rules: MaterialRule[] }>("POST", `/equipment/material-rules/${id}/verify`, { actor: operator })));
  return (
    <div className="space-y-4">
      <Card title="Material compatibility">
        <div className="mb-2 flex flex-wrap gap-2 text-xs">
          <select value={process} onChange={(e) => setProcess(e.target.value)} className={input} aria-label="Process">
            <option value="">Any process</option>
            {ov.processes.map((p) => (
              <option key={p.slug} value={p.slug}>
                {p.name}
              </option>
            ))}
          </select>
          <select value={material} onChange={(e) => setMaterial(e.target.value)} className={input} aria-label="Material">
            <option value="">Any material</option>
            {ov.materials.map((m) => (
              <option key={m.slug} value={m.slug}>
                {m.name}
              </option>
            ))}
          </select>
        </div>
        <ErrorBox error={act.error ?? rules.error} />
        <table className="w-full text-xs">
          <tbody>
            {(rules.data?.rules ?? []).map((r) => (
              <tr key={r.id} className="border-t border-line/40 align-top">
                <td className="py-1 text-text">{r.material}</td>
                <td className="text-mute">{r.process ?? r.type_name}</td>
                <td>
                  <Badge tone={r.verdict === "prohibited" || r.verdict === "incompatible" ? "bad" : r.verdict === "conditional" ? "warn" : "ok"}>{r.verdict}</Badge>
                </td>
                <td className="text-mute">
                  {r.reason}
                  {r.conditions && <div className="text-[11px]">{r.conditions}</div>}
                </td>
                <td>
                  <EvidenceBadge e={r.evidence} />
                  {r.source_url && (
                    <a href={r.source_url} target="_blank" rel="noreferrer" className="ml-1 text-gold hover:underline">
                      source
                    </a>
                  )}
                </td>
                <td>
                  {r.evidence !== "verified" && (
                    <Button small tone="ghost" disabled={!operator || act.busy} onClick={() => void verify(r.id)}>
                      I verified this
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
      <Card title={`Processes (${ov.processes.length})`}>
        <ul className="grid gap-1 text-xs md:grid-cols-2">
          {ov.processes.map((p) => (
            <li key={p.slug}>
              <span className="text-text">{p.name}</span> <span className="text-mute">food contact: {p.food_safe}</span>
              {typeof p.art.guidance === "string" && <div className="text-[11px] text-mute">{p.art.guidance}</div>}
            </li>
          ))}
        </ul>
        <div className="mt-3 text-xs text-gold">Processes that go together</div>
        <ul className="text-[11px] text-mute">
          {ov.relations.map((r, i) => (
            <li key={i}>
              {r.from.replaceAll("_", " ")} {r.kind === "sequence" ? "→" : "+"} {r.to.replaceAll("_", " ")}: {r.note}
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

function Compare({ ov }: { ov: Overview }) {
  const [ids, setIds] = useState<string[]>([]);
  const cmp = useData(
    () => (ids.length >= 2 ? get<{ models: EqModel[]; fields: string[]; labels: Record<string, string>; rows: Record<string, (Spec | null)[]> }>(`/equipment/compare?${ids.map((i) => `ids=${i}`).join("&")}`) : Promise.resolve(null)),
    [ids.join(",")],
  );
  return (
    <Card title="Compare machines">
      <div className="mb-2 flex flex-wrap gap-1">
        {ov.models.map((m) => (
          <button
            key={m.id}
            type="button"
            onClick={() => setIds(ids.includes(m.id) ? ids.filter((x) => x !== m.id) : [...ids, m.id].slice(-6))}
            className={cx("rounded border px-1.5 py-0.5 text-[11px]", ids.includes(m.id) ? "border-gold text-gold" : "border-line text-mute")}
          >
            {m.name}
          </button>
        ))}
      </div>
      {ids.length < 2 ? (
        <p className="text-xs text-mute">Choose two to six machines.</p>
      ) : cmp.data ? (
        <div className="overflow-auto">
          <table className="w-full text-xs">
            <thead>
              <tr>
                <th />
                {cmp.data.models.map((m) => (
                  <th key={m.id} className="px-2 text-left text-text">
                    {m.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {cmp.data.fields.map((f) => (
                <tr key={f} className="border-t border-line/40 align-top">
                  <td className="py-1 text-mute">{cmp.data?.labels[f] ?? f}</td>
                  {(cmp.data?.rows[f] ?? []).map((s, i) => (
                    <td key={i} className="px-2 py-1">
                      {s ? <SpecValue s={s} /> : <span className="text-mute">—</span>}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <Loading />
      )}
    </Card>
  );
}

function Opportunities({ open }: { open: (id: string) => void }) {
  const data = useData(() => get<{ opportunities: Opportunity[]; note: string }>("/equipment/opportunities"), []);
  if (!data.data) return data.error ? <ErrorBox error={data.error} /> : <Loading what="Working out opportunities" />;
  return (
    <Card title="Equipment opportunity reports">
      <p className="mb-2 text-xs text-warn">{data.data.note}</p>
      <ul className="space-y-3">
        {data.data.opportunities.map((o) => (
          <li key={`${o.model_id ?? o.type_slug}`} className="rounded border border-line/60 p-2">
            <div className="mb-1 flex items-center gap-2">
              {o.model_id ? (
                <button type="button" className="text-text hover:text-gold" onClick={() => open(o.model_id as string)}>
                  {o.name}
                </button>
              ) : (
                <span className="text-text">{o.name} (type)</span>
              )}
              <Badge>{o.ownership}</Badge>
              <Badge tone="gold">score {o.score}</Badge>
            </div>
            <OpportunityView o={o} />
          </li>
        ))}
      </ul>
    </Card>
  );
}

function ResearchTab({ ov, reload, open }: { ov: Overview; reload: () => void; open: (id: string) => void }) {
  const { operator } = useOperator();
  const act = useAction();
  const [q, setQ] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const ask = () =>
    act.run(async () => {
      const r = await send<{ message: string }>("POST", "/equipment/research", { actor: operator, query: q.trim() });
      setMsg(r.message);
      setQ("");
      reload();
    });
  return (
    <Card title="Research a machine">
      <p className="mb-2 text-xs text-mute">
        The model drafts a profile from what it knows (it can&apos;t browse). The result is a <strong>proposed</strong> machine whose every field is AI-generated and unverified until you
        check it against the manufacturer. New equipment types it names are added as discovered types.
      </p>
      <div className="flex flex-wrap gap-2">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. xTool S1 40W, Mimaki UJF-3042" maxLength={300} className={`${input} w-80`} aria-label="Research query" />
        <Button small tone="gold" disabled={!operator || act.busy || q.trim().length < 3} onClick={() => void ask()}>
          Research
        </Button>
      </div>
      {msg && <p className="mt-1 text-xs text-mute">{msg}</p>}
      <ErrorBox error={act.error} />
      <ul className="mt-3 space-y-1 text-xs">
        {ov.research.map((r) => (
          <li key={r.id}>
            <Badge tone={r.status === "done" ? "ok" : r.status === "failed" ? "bad" : "warn"}>{r.status}</Badge> {r.query}{" "}
            {r.model_id && (
              <button type="button" className="text-gold hover:underline" onClick={() => open(r.model_id as string)}>
                open proposal
              </button>
            )}{" "}
            <span className="text-mute">
              {r.detail} · {r.requested_by} · {when(r.created_at)}
            </span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function RulesTab({ ov, setOv }: { ov: Overview; setOv: (o: Overview) => void }) {
  const { operator } = useOperator();
  const act = useAction();
  const [modelId, setModelId] = useState("");
  const [maker, setMaker] = useState("");
  const add = (effect: "include" | "exclude") =>
    act.run(async () => {
      await send("POST", "/equipment/rules", { actor: operator, scope: "global", effect, model_id: modelId || null, manufacturer: modelId ? null : maker || null });
      setOv(await get<Overview>("/equipment"));
    });
  const remove = (id: string) =>
    act.run(async () => {
      await send("POST", `/equipment/rules/${id}/remove`, { actor: operator });
      setOv(await get<Overview>("/equipment"));
    });
  const removePreset = (id: string) => act.run(async () => setOv(await send<Overview>("POST", `/equipment/presets/${id}/remove`, { actor: operator })));
  const makers = [...new Set(ov.models.map((m) => m.manufacturer))].sort((a, b) => a.localeCompare(b));
  return (
    <div className="space-y-4">
      <Card title="Machine and manufacturer rules">
        <p className="mb-2 text-xs text-mute">
          Global rules apply to every run, project, brand and preset. To exclude a whole category or type (for example laser engraving), use the{" "}
          <Link href="/exclusions" className="text-gold hover:underline">
            Exclusions
          </Link>{" "}
          page: equipment categories are in the same area tree. Brand and project equipment restrictions are set on their pages.
        </p>
        <div className="flex flex-wrap gap-2 text-xs">
          <select value={modelId} onChange={(e) => setModelId(e.target.value)} className={input} aria-label="Rule machine">
            <option value="">A machine…</option>
            {ov.models.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </select>
          <select value={maker} onChange={(e) => setMaker(e.target.value)} disabled={!!modelId} className={input} aria-label="Rule manufacturer">
            <option value="">…or a manufacturer</option>
            {makers.map((m) => (
              <option key={m}>{m}</option>
            ))}
          </select>
          <Button small tone="danger" disabled={!operator || act.busy || (!modelId && !maker)} onClick={() => void add("exclude")}>
            Exclude everywhere
          </Button>
        </div>
        <ErrorBox error={act.error} />
        <ul className="mt-2 space-y-1 text-xs">
          {ov.rules.map((r) => (
            <li key={r.id}>
              <Badge tone={r.effect === "exclude" ? "bad" : "ok"}>{r.effect}</Badge> {r.model_name ?? r.manufacturer} <span className="text-mute">({r.scope}{r.scope_ref ? ` ${r.scope_ref.slice(0, 8)}` : ""}, by {r.created_by})</span>
              <Button small tone="ghost" disabled={!operator || act.busy} onClick={() => void remove(r.id)}>
                Remove
              </Button>
            </li>
          ))}
        </ul>
      </Card>
      <Card title="Equipment presets">
        <p className="mb-2 text-xs text-mute">Saved from the Equipment section of the Generation Control Center; load them there.</p>
        {ov.presets.length === 0 ? (
          <p className="text-xs text-mute">None yet.</p>
        ) : (
          <ul className="space-y-1 text-xs">
            {ov.presets.map((p) => (
              <li key={p.id}>
                <span className="text-text">{p.name}</span> <Badge>{p.selection.strategy}</Badge> <span className="text-mute">{(p.selection.picks ?? []).length} picks</span>
                <Button small tone="ghost" disabled={!operator || act.busy} onClick={() => void removePreset(p.id)}>
                  Remove
                </Button>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

export default function EquipmentPage() {
  const data = useData(() => get<Overview>("/equipment"), []);
  const [tab, setTab] = useState<Tab>("mine");
  const [model, setModel] = useState<string | null>(null);
  useEffect(() => {
    const p = new URLSearchParams(window.location.search);
    const m = p.get("model");
    if (m) setModel(m);
    const t = p.get("tab") as Tab | null;
    if (t && TABS.some((x) => x[0] === t)) setTab(t);
  }, []);
  const ov = data.data;
  const counts = useMemo(() => {
    const h = ov?.holdings ?? [];
    return { owned: h.filter((x) => x.capability_class === "current").length, planned: h.filter((x) => x.capability_class === "planned").length };
  }, [ov]);
  return (
    <div>
      <PageHeader
        title="Equipment"
        intro="Manufacturing equipment the factory knows, what you own, and what each machine makes possible. Specifications say how they are known (verified, sourced, estimate, AI-generated). Nothing is assumed owned, and nothing is authorized for production without verified, compatible equipment."
      />
      <ErrorBox error={data.error} />
      {!ov ? (
        <Loading />
      ) : (
        <>
          <div className="mb-4 grid gap-3 sm:grid-cols-4">
            <Stat label="Owned and verified" value={counts.owned} />
            <Stat label="Planned" value={counts.planned} />
            <Stat label="Machines in the library" value={ov.models.length} />
            <Stat label="Categories" value={ov.categories.length} />
          </div>
          <nav className="mb-4 flex flex-wrap gap-1" aria-label="Equipment sections">
            {TABS.map(([k, l]) => (
              <button key={k} type="button" onClick={() => setTab(k)} aria-pressed={tab === k} className={cx("rounded border px-2 py-1 text-xs", tab === k ? "border-gold text-gold" : "border-line text-mute hover:border-gold/50")}>
                {l}
              </button>
            ))}
          </nav>
          {model && (
            <Card title="Machine" className="mb-4" right={<Button small tone="ghost" onClick={() => setModel(null)}>Close</Button>}>
              <ModelPanel id={model} ov={ov} onChanged={() => void data.reload()} />
            </Card>
          )}
          {tab === "mine" && <MyEquipment ov={ov} setOv={data.setData} open={setModel} />}
          {tab === "library" && <Library ov={ov} open={setModel} />}
          {tab === "categories" && <Categories ov={ov} />}
          {tab === "compat" && <Compatibility ov={ov} />}
          {tab === "compare" && <Compare ov={ov} />}
          {tab === "opportunities" && <Opportunities open={setModel} />}
          {tab === "research" && <ResearchTab ov={ov} reload={() => void data.reload()} open={setModel} />}
          {tab === "rules" && <RulesTab ov={ov} setOv={data.setData} />}
          {ov.models.length === 0 && <Empty>No machines yet.</Empty>}
        </>
      )}
    </div>
  );
}

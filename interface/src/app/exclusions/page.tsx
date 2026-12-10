"use client";

import { ReadButtons } from "@/components/Notify";
import Link from "next/link";
import { useState } from "react";
import { assetUrl, get, send, type BrandSummary, type CreativeMode, type Quarantined, type Suggestion, type TaxonomyView } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { RuleEditor } from "@/components/Rules";
import { Badge, Button, Card, Empty, ErrorBox, Loading, PageHeader, input, when } from "@/components/ui";

function Suggestions() {
  const { operator } = useOperator();
  const list = useData(() => get<Suggestion[]>("/exclusion-suggestions"), []);
  const act = useAction();
  const decide = (id: string, d: "accept" | "dismiss") => act.run(async () => list.setData(await send<Suggestion[]>("POST", `/exclusion-suggestions/${id}/${d}`, { actor: operator })));
  return (
    <Card
      title="Suggested exclusions"
      right={
        <Button small disabled={!operator || act.busy} onClick={() => act.run(async () => list.setData(await send<Suggestion[]>("POST", "/exclusion-suggestions/refresh", { actor: operator })))}>
          Check my ratings
        </Button>
      }
    >
      <ErrorBox error={act.error ?? list.error} />
      <p className="mb-2 text-xs text-mute">From repeated low ratings. The factory only suggests; an exclusion is made only when you accept (as a soft global exclusion you can change).</p>
      {list.data?.length === 0 && <p className="text-xs text-mute">No suggestions.</p>}
      <ul className="space-y-2 text-sm">
        {list.data?.map((s) => (
          <li key={s.id} className="flex flex-wrap items-center gap-2">
            <span className="text-text">{s.area_name ?? s.keyword}</span>
            <span className="text-xs text-mute">{s.reason}</span>
            <Button small tone="gold" disabled={!operator || act.busy} onClick={() => void decide(s.id, "accept")}>
              Exclude
            </Button>
            <Button small tone="ghost" disabled={!operator || act.busy} onClick={() => void decide(s.id, "dismiss")}>
              Dismiss
            </Button>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Quarantine() {
  const { operator } = useOperator();
  const list = useData(() => get<Quarantined[]>("/quarantine"), []);
  const act = useAction();
  const [reason, setReason] = useState("");
  const release = (q: Quarantined) =>
    act.run(async () => {
      list.setData(await send<Quarantined[]>("POST", "/quarantine/release", { actor: operator, kind: q.kind, id: q.id, reason }));
      setReason("");
    });
  return (
    <Card title={`Quarantine (${list.data?.length ?? 0})`}>
      <p className="mb-2 text-xs text-mute">Work that broke a strict exclusion is kept here, never deleted, and stays out of the libraries until you release it.</p>
      <ErrorBox error={act.error ?? list.error} />
      {!list.data ? (
        <Loading />
      ) : list.data.length === 0 ? (
        <Empty>Nothing quarantined.</Empty>
      ) : (
        <>
          <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Reason for releasing (needed)" maxLength={500} className={`${input} mb-2 w-full`} />
          <ul className="space-y-2" data-testid="quarantine">
            {list.data.map((q) => (
              <li key={q.id} className="flex gap-3 rounded border border-line p-2 text-xs">
                {q.thumbnail_asset_id && <img src={assetUrl(q.thumbnail_asset_id)} alt="" className="art-surface h-20 w-20 rounded object-cover" />}
                <div className="flex-1">
                  <div className="text-sm text-text">
                    {q.title} <Badge>{q.kind}</Badge>
                  </div>
                  {q.violations.map((v) => (
                    <div key={v.id} className="text-mute">
                      {v.stage} · {v.severity}: {v.detail}
                    </div>
                  ))}
                  <div className="mt-1 flex gap-2">
                    {q.run_id && (
                      <Link href={`/generate?run=${q.run_id}`} className="text-gold hover:underline">
                        run
                      </Link>
                    )}
                    <span className="text-mute">{when(q.created_at)}</span>
                    <Button small disabled={!operator || act.busy || reason.trim().length < 3} onClick={() => void release(q)}>
                      Release to the library
                    </Button>
                  </div>
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
    </Card>
  );
}

function CustomArea() {
  const { operator } = useOperator();
  const tax = useData(() => get<TaxonomyView>("/taxonomy"), []);
  const act = useAction();
  const [name, setName] = useState("");
  const [parent, setParent] = useState("");
  const [synonyms, setSynonyms] = useState("");
  const roots = (tax.data?.areas ?? []).filter((a) => !a.parent_id || a.kind === "category");
  return (
    <Card title="Add a creative area">
      <ErrorBox error={act.error} />
      <form
        className="flex flex-wrap gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void act.run(async () => {
            tax.setData(await send<TaxonomyView>("POST", "/taxonomy/areas", { actor: operator, name, parent: parent || null, synonyms: synonyms.split(",").map((s) => s.trim()).filter(Boolean) }));
            setName("");
            setSynonyms("");
          });
        }}
      >
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Area name" maxLength={80} className={`${input} w-48`} />
        <select value={parent} onChange={(e) => setParent(e.target.value)} className={input} aria-label="Under">
          <option value="">New top-level category</option>
          {(tax.data?.areas ?? [])
            .slice()
            .sort((a, b) => a.name.localeCompare(b.name))
            .map((a) => (
              <option key={a.id} value={a.slug}>
                under {a.name}
              </option>
            ))}
        </select>
        <input value={synonyms} onChange={(e) => setSynonyms(e.target.value)} placeholder="Other words for it (comma separated)" className={`${input} w-64`} />
        <Button type="submit" small disabled={!operator || act.busy || name.trim().length < 2}>
          Add
        </Button>
      </form>
      <p className="mt-1 text-[11px] text-mute">
        {roots.length} categories. The factory also adds areas it discovers (marked “discovered”); they inherit any exclusion of their parent at once.
      </p>
    </Card>
  );
}

export default function ExclusionsPage() {
  const modes = useData(() => get<CreativeMode[]>("/modes"), []);
  const brands = useData(() => get<BrandSummary[]>("/brands"), []);
  const [scope, setScope] = useState<"mode" | "brand">("mode");
  const [ref, setRef] = useState("");
  return (
    <div>
      <PageHeader
        title="Exclusions"
        intro="What the factory must never explore, at any level. Global exclusions apply to everything and can't be overridden by a project, preset, mode or brand. Excluding never deletes existing work."
        actions={
          <span className="flex flex-wrap items-center gap-2">
            <ReadButtons items={[]} section="exclusions" />
          <Link href="/generate" className="text-sm text-gold hover:underline">
            Generation Control Center
          </Link>
          </span>
        }
      />
      <div className="grid gap-4 xl:grid-cols-[1fr_440px]">
        <div className="space-y-4">
          <Card title="Global (everything the factory does)">
            <RuleEditor scope="global" allowInclude={false} />
          </Card>
          <Card title="For one creative mode or brand">
            <div className="mb-2 flex flex-wrap gap-2">
              <select
                value={scope}
                onChange={(e) => {
                  setScope(e.target.value as "mode" | "brand");
                  setRef("");
                }}
                className={input}
              >
                <option value="mode">Creative mode</option>
                <option value="brand">Brand</option>
              </select>
              <select value={ref} onChange={(e) => setRef(e.target.value)} className={input} aria-label="Which">
                <option value="">Choose…</option>
                {scope === "mode"
                  ? modes.data?.map((m) => (
                      <option key={m.name} value={m.name}>
                        {m.name.replaceAll("_", " ")}
                      </option>
                    ))
                  : brands.data?.map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.name}
                      </option>
                    ))}
              </select>
            </div>
            {ref ? <RuleEditor key={`${scope}-${ref}`} scope={scope} scopeRef={ref} /> : <p className="text-xs text-mute">Project rules are set on each project&apos;s page.</p>}
          </Card>
        </div>
        <div className="space-y-4">
          <Quarantine />
          <Suggestions />
          <CustomArea />
        </div>
      </div>
    </div>
  );
}

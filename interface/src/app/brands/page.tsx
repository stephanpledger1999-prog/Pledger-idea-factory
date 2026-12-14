"use client";

import { GroupDnaCard } from "@/components/Dna";
import Link from "next/link";
import { Suspense, useEffect, useState, type ReactNode } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { BatchBanner, FollowButton, NewBadge, ReadButtons } from "@/components/Notify";
import { useBatchIds, useMarkOpened, useNotify, useUnread } from "@/lib/notify";
import { assetUrl, get, send, type BrandDetail, type BrandDevelopment, type BrandSummary } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Badge, Card, Empty, ErrorBox, Loading, PageHeader, cx, fullTime, input, when } from "@/components/ui";
import { JobForm } from "@/components/Jobs";
import { GenerationControl } from "@/components/GenerationControl";
import { RuleEditor } from "@/components/Rules";
import { EquipmentRestrictions } from "@/components/EquipmentSelection";
import { RunList } from "@/components/Runs";

/** ADR 0014's 15 lifecycle stages, plus dormant (reachable from any stage before launch). */
const STAGES: [string, string][] = [
  ["discovered", "1 Discovery"],
  ["concept", "2 Concept generation"],
  ["categorized", "3 Automatic categorization"],
  ["evaluated", "4 Preliminary evaluation"],
  ["identity", "5 Identity"],
  ["visual", "6 Visual"],
  ["collections", "7 Collections"],
  ["commercial_research", "8 Commercial research"],
  ["feasibility", "9 Feasibility"],
  ["strategic_development", "10 Strategic development"],
  ["human_review", "11 Human review"],
  ["market_validation", "12 Market validation"],
  ["launch_approval", "13 Launch approval"],
  ["active", "14 Active brand"],
  ["expansion", "15 Expansion"],
  ["dormant", "Dormant"],
];
const STAGE_LABEL = Object.fromEntries(STAGES);

type Concept = Record<string, unknown>;
function str(v: unknown): string {
  if (typeof v === "string") return v;
  if (typeof v === "number" || typeof v === "boolean") return String(v);
  return "";
}
const list = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="mt-4">
      <div className="text-[11px] uppercase tracking-[0.14em] text-gold">{title}</div>
      <div className="mt-1 text-sm">{children}</div>
    </div>
  );
}

function Field({ label, value }: { label: string; value: unknown }) {
  const v = str(value);
  if (!v) return null;
  return (
    <p className="mt-1">
      <span className="text-mute">{label}: </span>
      {v}
    </p>
  );
}

function ConceptView({ c }: { c: Concept }) {
  const values = list(c.values) as { name?: string; meaning?: string }[];
  const palette = list(c.palette) as { hex?: string; name?: string; role?: string }[];
  const logos = list(c.logo_concepts) as { name?: string; description?: string }[];
  const designs = list(c.product_designs) as Record<string, unknown>[];
  const claims = list(c.market_statements) as { statement?: string; provenance?: string }[];
  return (
    <>
      <Section title="Positioning">
        <Field label="Category" value={c.category} />
        <Field label="Audience" value={c.audience} />
        <Field label="Insight" value={c.insight} />
        <Field label="Positioning" value={c.positioning} />
        <Field label="Mission" value={c.mission} />
        <Field label="Vision" value={c.vision} />
        {list(c.goals).length > 0 && <Field label="Goals" value={list(c.goals).map(str).join("; ")} />}
      </Section>
      {values.length > 0 && (
        <Section title="Values">
          <ul className="space-y-1">
            {values.map((v, i) => (
              <li key={i}>
                <strong>{str(v.name)}</strong>
                <span className="text-mute"> {str(v.meaning)}</span>
              </li>
            ))}
          </ul>
        </Section>
      )}
      <Section title="Personality and voice">
        <Field label="Personality" value={list(c.personality).map(str).join(", ") || c.personality} />
        <Field label="Voice" value={c.voice} />
        {list(c.voice_examples).length > 0 && (
          <ul className="mt-1 space-y-1 border-l border-gold/40 pl-3 italic text-mute">
            {list(c.voice_examples).map((v, i) => (
              <li key={i}>“{str(v)}”</li>
            ))}
          </ul>
        )}
      </Section>
      {palette.length > 0 && (
        <Section title="Palette and type">
          <div className="flex flex-wrap gap-2">
            {palette.map((p, i) => (
              <div key={i} className="flex items-center gap-2 rounded border border-line p-1 pr-2 text-xs">
                <span className="h-6 w-6 rounded" style={{ background: str(p.hex) || "#000" }} />
                <span>
                  {str(p.name)} <span className="text-mute">{str(p.hex)} · {str(p.role)}</span>
                </span>
              </div>
            ))}
          </div>
          <Field label="Typography" value={c.typography} />
          <Field label="Visual direction" value={c.visual_direction} />
        </Section>
      )}
      {logos.length > 0 && (
        <Section title="Logo concepts">
          <ul className="space-y-1">
            {logos.map((l, i) => (
              <li key={i}>
                <strong>{str(l.name)}</strong> <span className="text-mute">{str(l.description)}</span>
              </li>
            ))}
          </ul>
        </Section>
      )}
      {(designs.length > 0 || c.collection_name) && (
        <Section title={`First collection${c.collection_name ? `: ${str(c.collection_name)}` : ""}`}>
          {c.collection_story ? <p className="text-mute">{str(c.collection_story)}</p> : null}
          <ul className="mt-1 space-y-1">
            {designs.map((d, i) => (
              <li key={i}>
                <strong>{str(d.name ?? d.title)}</strong> <span className="text-mute">{str(d.product_type)}</span>
                {d.description ? <span className="text-mute"> · {str(d.description)}</span> : null}
              </li>
            ))}
          </ul>
        </Section>
      )}
      {(c.philosophy || c.story || c.differentiation || list(c.slogans).length > 0 || list(c.name_alternatives).length > 0) && (
        <Section title="Story and language">
          <Field label="Philosophy" value={c.philosophy} />
          <Field label="Story" value={c.story} />
          <Field label="Differentiation" value={c.differentiation} />
          {list(c.slogans).length > 0 && <Field label="Slogans" value={list(c.slogans).map(str).join(" · ")} />}
          {list(c.name_alternatives).length > 0 && <Field label="Alternative names" value={list(c.name_alternatives).map(str).join(", ")} />}
        </Section>
      )}
      {(c.visual_guidelines || c.signature_artwork) && (
        <Section title="Visual identity guidelines">
          <Field label="Guidelines" value={c.visual_guidelines} />
          <Field label="Signature artwork" value={c.signature_artwork} />
        </Section>
      )}
      {[
        ["Clothing collection", c.clothing_collection],
        ["Headwear", c.headwear_designs],
        ["Packaging", c.packaging_concepts],
        ["Marketing", c.marketing_concepts],
        ["Future collections", c.future_collections],
      ].map(([title, v]) =>
        list(v).length > 0 ? (
          <Section key={String(title)} title={String(title)}>
            <ul className="space-y-1">
              {list(v).map((x, i) => (
                <li key={i} className="text-mute">
                  {typeof x === "object" && x ? Object.values(x as Record<string, unknown>).map(str).filter(Boolean).join(" · ") : str(x)}
                </li>
              ))}
            </ul>
          </Section>
        ) : null,
      )}
      {claims.length > 0 && (
        <Section title="Market statements">
          <ul className="space-y-1">
            {claims.map((m, i) => (
              <li key={i}>
                <Badge tone={m.provenance === "verified" ? "ok" : "warn"}>{str(m.provenance) || "unverified"}</Badge> {str(m.statement)}
              </li>
            ))}
          </ul>
          <p className="mt-1 text-xs text-mute">Unless marked verified, these are the model's estimates, not market research.</p>
        </Section>
      )}
    </>
  );
}

function Detail({ id, onChanged, opened }: { id: string; onChanged: () => void; opened: boolean }) {
  // Reload when the factory changes (a background development may have finished), and
  // mark the brand read only once the details shown are at least that fresh.
  const { summary } = useNotify();
  const rev = summary?.changed ?? "";
  const [shownRev, setShownRev] = useState<string | null>(null);
  const b = useData(
    () =>
      get<BrandDetail>(`/brands/${id}`).then((d) => {
        setShownRev(rev);
        return d;
      }),
    [id, rev],
  );
  const { operator } = useOperator();
  const act = useAction();
  // Read only when a person chose this brand, not when the page shows the first one.
  useMarkOpened("brand", opened && b.data?.id === id && shownRev === rev ? id : null);
  const d = b.data;
  if (!d || d.id !== id) return b.error ? <ErrorBox error={b.error} /> : <Loading />;
  const move = (stage: string) =>
    act.run(async () => {
      b.setData(await send<BrandDetail>("POST", `/brands/${id}/stage`, { actor: operator, stage }));
      onChanged();
    });
  const c = (d.concept ?? {}) as Concept;
  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold text-gold-hi">{d.name}</h2>
          {d.tagline && <p className="text-sm italic text-mute">{d.tagline}</p>}
          <Link href={`/brand-studio?id=${d.id}`} className="mt-1 inline-block text-sm text-gold underline" data-testid="open-in-studio">
            Open in the Brand Studio
          </Link>
        </div>
        <label className="text-xs text-mute">
          Stage{" "}
          <select value={d.stage} disabled={!operator || act.busy} onChange={(e) => void move(e.target.value)} className={input}>
            {STAGES.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
            {!STAGE_LABEL[d.stage] && <option value={d.stage}>{d.stage}</option>}
          </select>
        </label>
      </div>
      <ErrorBox error={act.error} />
      <p className="mt-2 text-xs text-warn">
        Working name only: at most a preliminary name screening has been made (not legal clearance, no trademark, domain or company search), and moving the stage
        starts, registers or publishes nothing. Nothing here is cleared for commercial use.
      </p>
      {d.images.length > 0 && (
        <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-3">
          {d.images.map((a) => (
            <Link key={a.id} href={`/artwork?id=${a.id}`} className="overflow-hidden rounded border border-line hover:border-gold/60">
              <img src={assetUrl(a.thumbnail_asset_id ?? a.master_asset_id)} alt={a.title} loading="lazy" className="art-surface aspect-square w-full object-contain" />
              <div className="truncate p-1 text-[11px]">
                {a.mode.replaceAll("_", " ")} · {a.title}
              </div>
            </Link>
          ))}
        </div>
      )}
      {d.collections.map((k) => (
        <p key={k.id} className="mt-2 text-xs text-mute">
          Collection <span className="text-text">{k.name}</span>: {k.concept} ({k.artwork_ids.length} pieces)
        </p>
      ))}
      {d.concept ? <ConceptView c={c} /> : <Empty>No concept recorded for this brand yet.</Empty>}
      <p className="mt-4 text-xs text-mute">
        Concept v{d.concept_version ?? "-"} · {fullTime(d.concept_created_at ?? d.created_at)}
      </p>
    </Card>
  );
}

const RISK_TONE: Record<string, "ok" | "warn" | "bad" | "plain"> = { low: "ok", medium: "warn", high: "bad", unknown: "plain" };

/** The brand's own creative workspace: where it came from, screening, gaps, its rules and
 * generation that understands its identity. */
function Workspace({ id }: { id: string }) {
  const dev = useData(() => get<BrandDevelopment>(`/brands/${id}/development`), [id]);
  const d = dev.data;
  if (!d) return dev.error ? <ErrorBox error={dev.error} /> : <Loading />;
  return (
    <div className="space-y-4" data-testid="brand-workspace">
      <Card title="Brand workspace">
        {d.sources.length > 0 && (
          <div className="mb-2 text-xs">
            <span className="text-mute">Developed from: </span>
            {d.sources.map((s) => (
              <Link key={s.id} href={s.kind === "artwork" ? `/artwork?id=${s.id}` : s.kind === "idea" ? `/ideas/view?id=${s.id}` : `/projects?id=${s.id}`} className="mr-2 inline-flex items-center gap-1 text-gold hover:underline">
                {s.thumbnail_asset_id && <img src={assetUrl(s.thumbnail_asset_id)} alt="" className="art-surface h-6 w-6 rounded object-cover" />}
                {s.title} <span className="text-mute">({s.relation})</span>
              </Link>
            ))}
          </div>
        )}
        {d.workspace_project_id && (
          <Link href={`/projects?id=${d.workspace_project_id}`} className="text-xs text-gold hover:underline">
            Open the brand&apos;s project (references and everything made for it)
          </Link>
        )}
        {d.gaps.length > 0 && (
          <ul className="mt-2 list-disc pl-5 text-xs text-warn">
            {d.gaps.map((g) => (
              <li key={g}>{g}</li>
            ))}
          </ul>
        )}
        {d.screening.length > 0 && (
          <div className="mt-3 text-xs">
            <div className="text-[11px] uppercase tracking-[0.14em] text-mute">Preliminary name and slogan screening (not legal clearance)</div>
            <ul className="mt-1 space-y-1">
              {d.screening.map((s, i) => (
                <li key={i}>
                  <Badge tone={RISK_TONE[s.risk] ?? "plain"}>{s.risk} risk</Badge> <span className="text-text">{s.subject}</span> <span className="text-mute">({s.kind.replace("_", " ")})</span>
                  {s.findings.length > 0 && <span className="text-mute"> · {s.findings.map((f) => (typeof f === "object" && f ? Object.values(f as Record<string, unknown>).map(str).join(": ") : str(f))).join("; ")}</span>}
                </li>
              ))}
            </ul>
            <p className="mt-1 text-[11px] text-mute">
              {d.screening[0]?.method} Still needed before any launch: {d.screening[0]?.still_needed}
            </p>
          </div>
        )}
      </Card>
      <Card title="Brand DNA">
        <GroupDnaCard brandId={id} name="this brand" />
      </Card>
      <Card title="Generate for this brand">
        <GenerationControl initial={{ brand_id: id, add_to_brand: true, output_types: ["artwork"], quantity: 3, exploration: "hybrid" }} compact context={<p className="text-xs text-mute">The run knows the brand&apos;s identity and portfolio, applies its rules, and adds what it makes to the brand.</p>} onStarted={() => void dev.reload()} />
      </Card>
      <Card title="Brand rules">
        <RuleEditor scope="brand" scopeRef={id} />
      </Card>
      <Card title="Brand equipment">
        <EquipmentRestrictions scope="brand" scopeRef={id} />
      </Card>
      <Card title="Runs for this brand">
        <RunList runs={d.runs} />
      </Card>
    </div>
  );
}

function Incubator() {
  const params = useSearchParams();
  const param = params.get("id");
  const batch = params.get("notification");
  const router = useRouter();
  const batchIds = useBatchIds(batch);
  const { summary } = useNotify();
  const unread = useUnread("brands");
  const brands = useData(() => get<BrandSummary[]>("/brands"), [summary?.counters.brands]);
  const [selected, setSelected] = useState<string | null>(null);
  const [opened, setOpened] = useState(false);
  useEffect(() => {
    if (param) setOpened(true);
  }, [param]);
  const [direction, setDirection] = useState("");
  useEffect(() => {
    if (param) setSelected(param);
    else if (!selected && brands.data?.[0]) setSelected(brands.data[0].id);
  }, [param, brands.data]);

  return (
    <div>
      <PageHeader
        title="Brand Incubator"
        intro="Whole brands the factory develops as possible future ventures: concept, identity, images and a first collection. Separate from Pledger's own look."
        actions={
          <>
            <Link href="/brand-studio?build=1" className="btn-gold rounded-md px-3 py-1.5 text-sm font-semibold">
              Build from my designs
            </Link>
            <Link href="/brand-studio" className="rounded-md border border-line px-3 py-1.5 text-sm hover:border-gold/60">
              Open the Brand Studio
            </Link>
          </>
        }
      />
      <Card title="Incubate a new brand" className="mb-4">
        <JobForm
          submitLabel="Incubate a brand"
          body={() => ({ kind: "incubate_brand", ...(direction.trim() ? { direction: direction.trim() } : {}) })}
          onFinished={() => void brands.reload()}
          note="About 5 to 10 minutes. Uses your plan sign-ins; never a paid API."
        >
          <input
            value={direction}
            onChange={(e) => setDirection(e.target.value)}
            maxLength={500}
            placeholder="Direction (optional), e.g. premium gym apparel for older lifters"
            className={`${input} w-full`}
          />
        </JobForm>
      </Card>
      <ErrorBox error={brands.error} />
      {batch && <BatchBanner id={batch} onClear={() => router.push("/brands")} />}
      <div className="mb-3 flex justify-end">
        <ReadButtons items={[]} section="brands" />
      </div>
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,560px)]">
        <div>
          {brands.data && brands.data.length === 0 ? (
            <Empty>No brands yet. Incubate one above.</Empty>
          ) : (
            <div className="grid gap-3 sm:grid-cols-2">
              {brands.data?.filter((b) => !batchIds || batchIds.has(b.id)).map((b) => (
                <button
                  key={b.id}
                  onClick={() => {
                    setOpened(true);
                    setSelected(b.id);
                  }}
                  className={cx("flex gap-3 rounded-md border p-2 text-left transition", selected === b.id ? "border-gold" : "border-line hover:border-gold/60")}
                >
                  {b.cover_asset_id ? (
                    <img src={assetUrl(b.cover_asset_id)} alt="" loading="lazy" className="art-surface h-20 w-20 shrink-0 rounded object-contain" />
                  ) : (
                    <div className="h-20 w-20 shrink-0 rounded bg-coal" />
                  )}
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5 truncate font-semibold">
                      <NewBadge show={unread.has(`brand:${b.id}`)} />
                      <span className="truncate">{b.name}</span>
                      {(summary?.brands[b.id] ?? 0) > (unread.has(`brand:${b.id}`) ? 1 : 0) && (
                        <span className="text-[11px] font-normal text-gold" title="New designs and updates for this brand">
                          {(summary?.brands[b.id] ?? 0) - (unread.has(`brand:${b.id}`) ? 1 : 0)} new
                        </span>
                      )}
                    </div>
                    <div className="truncate text-xs text-mute">{b.tagline ?? b.category ?? ""}</div>
                    <div className="mt-1 flex flex-wrap items-center gap-1">
                      <Badge tone={b.stage === "dormant" ? "plain" : "gold"}>{STAGE_LABEL[b.stage] ?? b.stage}</Badge>
                      <span className="text-[11px] text-mute">
                        {b.image_count} images · {when(b.created_at)}
                      </span>
                    </div>
                    {b.palette.length > 0 && (
                      <div className="mt-1 flex h-2 overflow-hidden rounded">
                        {b.palette.map((h, i) => (
                          <span key={i} className="flex-1" style={{ background: h }} />
                        ))}
                      </div>
                    )}
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>
        <div className="space-y-4">
          {selected ? (
            <>
              <div className="flex flex-wrap items-center justify-end gap-2">
                <ReadButtons items={[]} section="brands" filter={{ brand_id: selected }} />
                <FollowButton type="brand" id={selected} label="this brand" />
              </div>
              <Detail key={selected} id={selected} opened={opened} onChanged={() => void brands.reload()} />
              <Workspace key={`w-${selected}`} id={selected} />
            </>
          ) : (
            <Empty>Select a brand.</Empty>
          )}
        </div>
      </div>
    </div>
  );
}

export default function BrandsPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Incubator />
    </Suspense>
  );
}

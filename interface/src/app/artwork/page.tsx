"use client";

import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { BatchBanner, NewBadge, ReadButtons, ShowFilter, type Show } from "@/components/Notify";
import { useMarkOpened, useNotify } from "@/lib/notify";
import { AddToProject } from "@/components/AddToProject";
import { assetUrl, get, send, type ArtworkDetail, type ArtworkFacets, type ArtworkPage, type ArtworkSummary, type ArtworkVersion, type JobRequest, type ProductSpec } from "@/lib/api";

type VersionKind = NonNullable<JobRequest["version_kinds"]>[number];
type RedrawTarget = NonNullable<JobRequest["redraw"]>[number];
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Badge, Button, Card, Empty, ErrorBox, Loading, PageHeader, cx, fullTime, input, when } from "@/components/ui";
import { JobForm } from "@/components/Jobs";
import { ConceptPanel, SelectionBar } from "@/components/Concept";
import { QualityPanel } from "@/components/Quality";
import { DnaPanel } from "@/components/Dna";

const STATUSES = ["draft", "shortlisted", "favorite", "archived", "rejected"] as const;
const STATUS_LABEL: Record<string, string> = {
  draft: "Back to draft",
  shortlisted: "Shortlist",
  favorite: "Favorite",
  archived: "Archive",
  rejected: "Reject",
};
const IP_LABEL: Record<string, string> = {
  original: "Original",
  fan_art: "Fan art",
  public_domain: "Public domain",
  licensed: "Licensed",
  reference_inspired: "Reference-inspired",
};
const COMMERCIAL_LABEL: Record<string, string> = {
  exploration_only: "Exploration only",
  needs_rights_review: "Needs rights review",
  cleared: "Cleared for commercial use",
  blocked: "Blocked",
};

const pretty = (s: string) => s.replaceAll("_", " ");

function statusTone(s: string) {
  return s === "favorite" ? "gold" : s === "rejected" ? "bad" : s === "shortlisted" ? "ok" : "plain";
}

function commercialTone(s: string) {
  return s === "cleared" ? "ok" : s === "blocked" ? "bad" : s === "needs_rights_review" ? "warn" : "plain";
}

/** Fan art and other borrowed IP must be impossible to miss. */
function needsRights(a: Pick<ArtworkSummary, "ip_basis">) {
  return a.ip_basis === "fan_art" || a.ip_basis === "reference_inspired" || a.ip_basis === "licensed";
}

function Score({ label, value, hint }: { label: string; value: number | null | undefined; hint: string }) {
  return (
    <div className="rounded-md border border-line p-3">
      <div className="text-[11px] uppercase tracking-[0.14em] text-mute">{label}</div>
      <div className="mt-1 text-xl font-semibold">{value == null ? <span className="text-mute">not scored</span> : value.toFixed(1)}</div>
      <div className="text-[11px] text-mute">{hint}</div>
    </div>
  );
}

function Reference({ value }: { value: unknown }) {
  if (value && typeof value === "object") {
    const r = value as { work?: string; owner?: string; elements?: unknown };
    // make-art stores elements as one sentence; older or hand-made rows may use a list.
    const elements = Array.isArray(r.elements) ? r.elements.map(String).join(", ") : typeof r.elements === "string" ? r.elements : "";
    return (
      <li>
        <span className="text-text">{r.work ?? "Unnamed work"}</span>
        {r.owner && <span> · owned by {r.owner}</span>}
        {elements && <span> · uses {elements}</span>}
      </li>
    );
  }
  return <li>{String(value)}</li>;
}

function IpPanel({ d }: { d: ArtworkDetail }) {
  const borrowed = needsRights(d);
  return (
    <div className={cx("mt-3 rounded-md border px-3 py-2 text-sm", borrowed ? "border-warn/60 bg-warn/5" : "border-line")}>
      <div className="flex flex-wrap items-center gap-2">
        <strong className={borrowed ? "text-warn" : "text-text"}>{IP_LABEL[d.ip_basis] ?? pretty(d.ip_basis)}</strong>
        <Badge tone={commercialTone(d.commercial_status)}>{COMMERCIAL_LABEL[d.commercial_status] ?? pretty(d.commercial_status)}</Badge>
      </div>
      {d.ip_references.length > 0 && (
        <ul className="mt-2 list-disc space-y-0.5 pl-5 text-xs text-mute">
          {d.ip_references.map((r, i) => (
            <Reference key={i} value={r} />
          ))}
        </ul>
      )}
      {d.commercial_status === "cleared" ? (
        <p className="mt-2 text-xs text-mute">
          Cleared by <span className="text-text">{d.cleared_by}</span> {when(d.cleared_at)}: {d.clearance_basis}
        </p>
      ) : (
        <p className="mt-2 text-xs text-mute">
          {borrowed ? "Uses someone else's intellectual property. " : ""}
          Not cleared for commercial use. Nothing in the factory clears artwork automatically. Clearing is a person's decision with a stated basis
          (a license, ownership or public domain), recorded on the command line:
          <code className="mt-1 block break-all rounded bg-ink px-2 py-1 text-[11px] text-text">
            uv run python -m idea_factory.cli clear-artwork {d.id} --by &quot;Your name&quot; --basis &quot;license or ownership reference&quot;
          </code>
        </p>
      )}
    </div>
  );
}

function ProductFiles({ artworkId, onDone }: { artworkId: string; onDone: () => void }) {
  const specs = useData(() => get<ProductSpec[]>("/product-specs"), []);
  const [chosen, setChosen] = useState<string[]>([]);
  const [mockup, setMockup] = useState(false);
  const toggle = (k: string) => setChosen((c) => (c.includes(k) ? c.filter((x) => x !== k) : c.length < 12 ? [...c, k] : c));
  return (
    <details className="mt-4 rounded-md border border-line p-2">
      <summary className="cursor-pointer text-xs text-gold">Make product files</summary>
      <div className="mt-2">
        <JobForm
          submitLabel={`Make ${chosen.length || ""} product file${chosen.length === 1 ? "" : "s"}`}
          disabled={chosen.length === 0}
          body={() => ({ kind: "adapt", artwork_id: artworkId, products: chosen, mockup })}
          onFinished={(job) => {
            if (job.state === "finished") setChosen([]);
            onDone();
          }}
          note="Files are cut from the untouched master on this computer. Mockups also use your ChatGPT plan."
        >
          <div className="grid grid-cols-2 gap-1 text-xs sm:grid-cols-3">
            {specs.data?.map((p) => (
              <label key={p.key} className="flex items-center gap-1" title={`${p.method}, ${p.width_in}×${p.height_in} in`}>
                <input type="checkbox" checked={chosen.includes(p.key)} onChange={() => toggle(p.key)} />
                {p.kind.replaceAll("_", " ")} · {p.placement.replaceAll("_", " ")}
              </label>
            ))}
          </div>
          <label className="flex items-center gap-1 text-xs text-mute">
            <input type="checkbox" checked={mockup} onChange={(e) => setMockup(e.target.checked)} /> also make mockups (pictures of the product)
          </label>
        </JobForm>
      </div>
    </details>
  );
}

const LOCAL_VERSIONS: { kind: VersionKind; label: string }[] = [
  { kind: "bw", label: "black and white" },
  { kind: "one_color_white", label: "one colour, white ink (dark garments)" },
  { kind: "one_color_black", label: "one colour, black ink (light garments)" },
  { kind: "dark_tee", label: "white ink plus accents (dark garments)" },
  { kind: "inverted", label: "inverted colours" },
  { kind: "duotone", label: "two inks (charcoal and gold)" },
  { kind: "transparent", label: "original colours, transparent background (print master)" },
];
const DEFAULT_VERSIONS: VersionKind[] = ["bw", "one_color_white", "one_color_black", "dark_tee"];
const REDRAWS: { kind: RedrawTarget; label: string }[] = [
  { kind: "dark_tee", label: "for a black tee" },
  { kind: "one_color_white", label: "one white ink" },
  { kind: "one_color_black", label: "one black ink" },
  { kind: "two_color", label: "two-colour screen print" },
];
const EDGE_LABEL: Record<string, string> = {
  dither: "fine dots for partial ink (default)",
  threshold: "solid ink or nothing",
  soft: "soft edges (screen only, not for printing)",
};

function versionName(v: ArtworkVersion) {
  return v.kind.startsWith("redraw_") ? `${v.label} (redrawn by the image model)` : v.label;
}

/** Colour versions of one master: how each looks on a black and a white garment. */
function Versions({ d, onDone }: Readonly<{ d: ArtworkDetail; onDone: () => void }>) {
  const [kinds, setKinds] = useState<VersionKind[]>(d.versions.length ? [] : DEFAULT_VERSIONS);
  const [redraw, setRedraw] = useState<RedrawTarget[]>([]);
  const [edges, setEdges] = useState<"dither" | "threshold" | "soft">("dither");
  const flip = <T,>(xs: T[], x: T) => (xs.includes(x) ? xs.filter((y) => y !== x) : [...xs, x]);
  const wanted = kinds.length + redraw.length;
  return (
    <div className="mt-4">
      <div className="text-[11px] uppercase tracking-[0.14em] text-mute">Colour versions</div>
      {d.versions.length === 0 ? (
        <p className="mt-1 text-xs text-mute">None yet. Versions are separate artworks made from this master, which is never changed.</p>
      ) : (
        <div className="mt-1 grid grid-cols-2 gap-2" data-testid="artwork-versions">
          {d.versions.map((v) => (
            <Link key={v.id} href={`/artwork?id=${v.id}`} className="rounded border border-line p-1 text-[11px] hover:border-gold/60" title={v.title}>
              <div className="grid grid-cols-2 overflow-hidden rounded">
                <img src={assetUrl(v.master_asset_id)} alt={`${v.label} on black`} loading="lazy" className="aspect-square w-full bg-black object-contain" />
                <img src={assetUrl(v.master_asset_id)} alt={`${v.label} on white`} loading="lazy" className="aspect-square w-full bg-white object-contain" />
              </div>
              <div className="mt-1 truncate">{versionName(v)}</div>
              <div className="truncate text-mute">
                {v.provider === "local" ? "made on this computer" : v.provider}
                {v.edges ? ` · ${v.edges}` : ""} · {v.commercial_status.replaceAll("_", " ")}
              </div>
            </Link>
          ))}
        </div>
      )}
      <details className="mt-2 rounded-md border border-line p-2">
        <summary className="cursor-pointer text-xs text-gold">Make colour versions</summary>
        <div className="mt-2">
          <JobForm
            submitLabel={`Make ${wanted || ""} version${wanted === 1 ? "" : "s"}`}
            disabled={wanted === 0}
            body={() => ({ kind: "versions", artwork_id: d.id, version_kinds: kinds, redraw, edges })}
            onFinished={(job) => {
              if (job.state === "finished") {
                setKinds([]);
                setRedraw([]);
              }
              onDone();
            }}
            note="Local versions are made from the master on this computer and cost nothing. A redraw uses your ChatGPT plan (one image each, never retried) and counts against the adaptation mode's cap."
          >
            <div className="text-xs text-mute">Made on this computer</div>
            <div className="grid grid-cols-1 gap-1 text-xs sm:grid-cols-2">
              {LOCAL_VERSIONS.map((v) => (
                <label key={v.kind} className="flex items-center gap-1">
                  <input type="checkbox" checked={kinds.includes(v.kind)} onChange={() => setKinds(flip(kinds, v.kind))} />
                  {v.label}
                </label>
              ))}
            </div>
            <label className="flex items-center gap-1 text-xs text-mute">
              <span>Partial ink:</span>
              <select value={edges} onChange={(e) => setEdges(e.target.value as typeof edges)} className={input} aria-label="Partial ink">
                {Object.entries(EDGE_LABEL).map(([k, label]) => (
                  <option key={k} value={k}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <div className="text-xs text-mute">Redrawn by the image model (best for colourful art on dark garments)</div>
            <div className="grid grid-cols-2 gap-1 text-xs">
              {REDRAWS.map((v) => (
                <label key={v.kind} className="flex items-center gap-1">
                  <input type="checkbox" checked={redraw.includes(v.kind)} onChange={() => setRedraw(flip(redraw, v.kind))} />
                  {v.label}
                </label>
              ))}
            </div>
          </JobForm>
        </div>
      </details>
    </div>
  );
}

/** Shown in their own panel (design quality vs production checks). */
const QUALITY_KINDS = new Set(["visual_quality", "technical"]);

function Detail({ id, onChanged }: { id: string; onChanged: () => void }) {
  const a = useData(() => get<ArtworkDetail>(`/artwork/${id}`), [id]);
  const { operator } = useOperator();
  const act = useAction();
  const [note, setNote] = useState("");
  const [rating, setRating] = useState<number | null>(null);
  // Opening an artwork makes it read for the person looking (only them).
  useMarkOpened("artwork", a.data?.id === id ? id : null);
  const d = a.data;
  // Never show or act on a previously selected artwork while the new one loads.
  if (!d || d.id !== id) return a.error ? <ErrorBox error={a.error} /> : <Loading />;
  const mark = (status: string) =>
    act.run(async () => {
      a.setData(await send<ArtworkDetail>("POST", `/artwork/${id}/status`, { actor: operator, status, note }));
      setNote("");
      onChanged();
    });
  const rate = () =>
    act.run(async () => {
      a.setData(await send<ArtworkDetail>("POST", `/artwork/${id}/feedback`, { actor: operator, rating, note }));
      setNote("");
      setRating(null);
      onChanged();
    });
  const artistic = d.evaluations.filter((e) => e.kind === "artistic");
  const commercial = d.evaluations.filter((e) => e.kind === "commercial");
  return (
    <Card>
      <a href={assetUrl(d.master_asset_id)} target="_blank" rel="noreferrer" title="Open the master file">
        <img src={assetUrl(d.master_asset_id)} alt={d.title} className="art-surface w-full rounded-md" />
      </a>
      <h2 className="mt-3 text-lg font-semibold">{d.title}</h2>
      <div className="mt-1 flex flex-wrap items-center gap-2">
        <Badge tone={statusTone(d.status)}>{d.status}</Badge>
        <Badge>{pretty(d.mode)}</Badge>
        {d.brand_name && <Badge tone="gold">{d.brand_name}</Badge>}
        <span className="text-xs text-mute">
          {d.width && d.height ? `${d.width}×${d.height}` : ""} {d.aspect_ratio ?? ""} · {d.provider} {d.model ?? ""} · {fullTime(d.created_at)}
        </span>
      </div>
      {d.status !== "quarantined" && (
        <div className="mt-3 flex flex-wrap items-center gap-2" data-testid="artwork-actions">
          <Link href={`/studio?artwork=${d.id}&step=edit`} className="btn-gold rounded-md px-3 py-1.5 text-sm font-semibold hover:brightness-110" title="Change all or part of it; the original stays as it is">
            Edit artwork
          </Link>
          <Link href={`/studio?artwork=${d.id}&step=place`} className="rounded-md border border-line bg-coal px-3 py-1.5 text-sm hover:border-gold/60" title="Put it on a tee, hat or tumbler and save the layout">
            Place on product
          </Link>
          <AddToProject kind="artwork" id={d.id} title={d.title} />
        </div>
      )}
      {d.collections.length > 0 && <p className="mt-1 text-xs text-mute">In: {d.collections.join(", ")}</p>}
      <IpPanel d={d} />
      <p className="mt-3 whitespace-pre-line text-sm">{d.description}</p>
      <p className="mt-1 text-xs text-mute">
        {d.style} · {d.subject}
        {d.mood ? ` · ${d.mood}` : ""}
        {d.universe_name ? ` · universe: ${d.universe_name}` : ""}
        {d.characters.length > 0 ? ` · characters: ${d.characters.join(", ")}` : ""}
      </p>
      {d.palette.length > 0 && (
        <div className="mt-2 flex overflow-hidden rounded" title="Measured palette">
          {d.palette.map((p, i) => {
            const hex = String((p as { hex?: string }).hex ?? "#000");
            const share = Number((p as { share?: number }).share ?? 0);
            return <div key={i} style={{ background: hex, flexGrow: Math.max(share, 0.04) }} className="h-4" title={`${hex} ${(share * 100).toFixed(0)}%`} />;
          })}
        </div>
      )}
      {d.tags.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1">
          {d.tags.map((t) => (
            <Badge key={`${t.kind}:${t.value}`}>
              {t.kind}: {t.value}
            </Badge>
          ))}
        </div>
      )}

      <div className="mt-4 grid grid-cols-2 gap-2">
        <Score label="Artistic merit" value={d.artistic_score} hint={artistic[0] ? `${artistic[0].evaluator}, ${when(artistic[0].created_at)}` : "kept separate from sales"} />
        <Score label="Commercial fit" value={d.commercial_score} hint={commercial[0] ? `${commercial[0].evaluator}, ${when(commercial[0].created_at)}` : "kept separate from art"} />
      </div>
      {d.evaluations.some((e) => !QUALITY_KINDS.has(e.kind)) && (
        <details className="mt-2 text-xs text-mute">
          <summary className="cursor-pointer hover:text-gold">Score details</summary>
          {d.evaluations.filter((e) => !QUALITY_KINDS.has(e.kind)).map((e, i) => (
            <div key={i} className="mt-2">
              <span className="text-text">{e.kind}</span> by {e.evaluator}, {when(e.created_at)}
              <pre className="mt-1 whitespace-pre-wrap break-words">{JSON.stringify(e.scores, null, 1)}</pre>
            </div>
          ))}
        </details>
      )}

      <QualityPanel artworkId={d.id} />
      <DnaPanel artworkId={d.id} quarantined={d.status === "quarantined"} />

      {(d.product_applications.length > 0 || d.adaptations.length > 0) && (
        <div className="mt-4">
          <div className="text-[11px] uppercase tracking-[0.14em] text-mute">Product uses</div>
          {d.product_applications.length > 0 && <p className="mt-1 text-xs text-mute">Suggested: {d.product_applications.map(String).join(", ")}</p>}
          {(["mockup", "production"] as const).map((purpose) => {
            const items = d.adaptations.filter((ad) => ad.purpose === purpose);
            if (items.length === 0) return null;
            return (
              <div key={purpose} className="mt-2">
                <div className={cx("text-xs", purpose === "production" ? "text-ok" : "text-mute")}>
                  {purpose === "mockup" ? "Mockups (pictures of a product, not files to make it with)" : "Production drafts (checked automatically, not verified on a machine)"}
                </div>
                <div className="mt-1 grid grid-cols-3 gap-2">
                  {items.map((ad) => (
                    <a
                      key={ad.id}
                      href={assetUrl(ad.asset_id)}
                      target="_blank"
                      rel="noreferrer"
                      className={cx("rounded border p-1 text-[11px] hover:border-gold/60", purpose === "production" ? "border-ok/40" : "border-line")}
                    >
                      <img src={assetUrl(ad.asset_id)} alt={`${ad.product_kind} ${ad.purpose}`} loading="lazy" className="aspect-square w-full rounded bg-white object-contain" />
                      <div className="mt-1 truncate">
                        {ad.product_kind} · {ad.placement}
                      </div>
                      <div className="truncate text-mute">
                        {ad.method} · {ad.status}
                      </div>
                      {ad.readiness && (
                        <div
                          className={cx("truncate", ad.readiness === "print_candidate" ? "text-ok" : "text-warn")}
                          title={ad.readiness_reasons.join("\n")}
                          data-testid="adaptation-readiness"
                        >
                          {ad.readiness.replace("_", " ")}
                        </div>
                      )}
                    </a>
                  ))}
                </div>
              </div>
            );
          })}
          <p className="mt-1 text-[11px] text-mute">Adaptations are separate files; the master above is never changed.</p>
        </div>
      )}

      <Versions key={d.id} d={d} onDone={() => void a.reload()} />

      <ProductFiles artworkId={d.id} onDone={() => void a.reload()} />

      {(d.related.length > 0 || d.collections.length > 0) && (
        <div className="mt-4 space-y-1 text-xs text-mute">
          {d.collections.length > 0 && <div>Collections: {d.collections.join(", ")}</div>}
          {d.related.map((r) => (
            <div key={`${r.id}-${r.relation}`}>
              {r.relation}:{" "}
              <Link href={`/artwork?id=${r.id}`} className="text-gold hover:underline">
                {r.title}
              </Link>
            </div>
          ))}
        </div>
      )}

      <ErrorBox error={act.error} />
      <div className="mt-4 flex items-center gap-1" role="radiogroup" aria-label="Rating">
        {[1, 2, 3, 4, 5].map((n) => (
          <button
            key={n}
            onClick={() => setRating(rating === n ? null : n)}
            className={cx("text-lg leading-none", rating !== null && n <= rating ? "text-gold" : "text-line hover:text-gold/60")}
            aria-label={`${n} of 5`}
            aria-checked={rating === n}
            role="radio"
          >
            ★
          </button>
        ))}
        <span className="ml-2 text-xs text-mute">{d.rating == null ? "no ratings yet" : `average ${d.rating.toFixed(1)}`}</span>
      </div>
      <textarea value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} rows={2} placeholder="Note (optional)" className={`${input} mt-2 w-full`} />
      <div className="mt-2 flex flex-wrap gap-2">
        <Button small tone="gold" disabled={!operator || act.busy || (rating === null && !note.trim())} onClick={() => void rate()}>
          Save rating
        </Button>
        {STATUSES.filter((s) => s !== d.status).map((s) => (
          <Button key={s} small tone={s === "rejected" ? "danger" : "plain"} disabled={!operator || act.busy} onClick={() => void mark(s)}>
            {STATUS_LABEL[s]}
          </Button>
        ))}
      </div>

      <details className="mt-3 text-xs text-mute">
        <summary className="cursor-pointer hover:text-gold">Prompt and brief</summary>
        <p className="mt-2 whitespace-pre-line">
          <strong className="text-text">Prompt:</strong> {d.prompt}
        </p>
        <pre className="mt-2 whitespace-pre-wrap break-words">{JSON.stringify(d.brief, null, 1)}</pre>
        <p className="mt-2">Made by {d.created_by}</p>
      </details>
      {d.feedback.length > 0 && (
        <ul className="mt-3 space-y-1 border-t border-line/50 pt-2 text-xs text-mute">
          {d.feedback.map((f, i) => (
            <li key={i}>
              <span className="text-text">{f.actor}</span>
              {f.rating != null && <span className="text-gold"> {"★".repeat(f.rating)}</span>}
              {f.note && `: ${f.note}`} ({when(f.created_at)})
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function Select({ value, onChange, all, options }: { value: string; onChange: (v: string) => void; all: string; options: { value: string; label: string }[] }) {
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)} className={input}>
      <option value="">{all}</option>
      {options.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  );
}

const PAGE = 60;

function Library() {
  const params = useSearchParams();
  const param = params.get("id");
  const batch = params.get("notification");
  const router = useRouter();
  const { operator } = useOperator();
  const { summary } = useNotify();
  const [show, setShow] = useState<Show>("all");
  const [selected, setSelected] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState("");
  const [status, setStatus] = useState("");
  const [ipBasis, setIpBasis] = useState("");
  const [commercial, setCommercial] = useState("");
  const [tag, setTag] = useState("");
  const [collection, setCollection] = useState("");
  const [versions, setVersions] = useState(false);
  const [offset, setOffset] = useState(0);
  const [picking, setPicking] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);
  useEffect(() => {
    if (param) setSelected(param);
  }, [param]);
  const filters = [query, mode, status, ipBasis, commercial, tag, collection, versions, show, batch, operator];
  useEffect(() => setOffset(0), filters);
  const facets = useData(() => get<ArtworkFacets>("/artwork-facets"), []);
  const list = useData(
    () =>
      get<ArtworkPage>("/artwork", {
        q: query,
        mode,
        status,
        ip_basis: ipBasis,
        commercial_status: commercial,
        tag,
        collection,
        versions: versions || params.get("versions") ? "true" : undefined,
        limit: PAGE,
        offset,
        viewer: operator || undefined,
        show: operator ? show : "all",
        notification: batch ?? undefined,
      }),
    [...filters, offset],
  );
  // New badges follow the live counter.
  useEffect(() => {
    if (list.data) void list.reload();
  }, [summary?.counters.artwork, summary?.counters.artwork_versions]);
  const f = facets.data;
  const opts = (xs: { value: string; count: number }[] | undefined, label: (v: string) => string = pretty) =>
    (xs ?? []).map((x) => ({ value: x.value, label: `${label(x.value)} (${x.count})` }));
  const tagOptions = Object.entries(f?.tags ?? {}).flatMap(([kind, xs]) => xs.map((x) => ({ value: `${kind}:${x.value}`, label: `${kind}: ${x.value} (${x.count})` })));
  const collectionOptions = (f?.collections ?? []).map((c) => ({ value: c.id, label: `${c.name} (${c.count})` }));
  const total = list.data?.total ?? 0;

  return (
    <div>
      <PageHeader
        title="Artwork"
        intro="All artwork made so far. Open one to edit it, place it on a product or add it to a project. Artistic merit and commercial fit are scored separately, and nothing is cleared for commercial use without a person."
      />
      <form
        className="mb-4 flex flex-wrap gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          setQuery(q.trim());
        }}
      >
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search title, subject, style" maxLength={200} className={`${input} w-64`} />
        <Button small type="submit">
          Search
        </Button>
        <Select value={mode} onChange={setMode} all="All modes" options={opts(f?.modes)} />
        <Select value={status} onChange={setStatus} all="Active (hides archived, rejected, quarantined)" options={opts(f?.statuses)} />
        <Select value={ipBasis} onChange={setIpBasis} all="Any IP basis" options={opts(f?.ip_bases, (v) => IP_LABEL[v] ?? pretty(v))} />
        <Select value={commercial} onChange={setCommercial} all="Any commercial status" options={opts(f?.commercial_statuses, (v) => COMMERCIAL_LABEL[v] ?? pretty(v))} />
        <Select value={tag} onChange={setTag} all="Any tag" options={tagOptions} />
        <Select value={collection} onChange={setCollection} all="Any collection" options={collectionOptions} />
        <label className="flex items-center gap-1 text-xs text-mute" title="Colour versions are shown on their master; tick to list them here too">
          <input type="checkbox" checked={versions} onChange={(e) => setVersions(e.target.checked)} /> show colour versions
        </label>
        <ShowFilter value={show} onChange={setShow} />
      </form>
      {batch && <BatchBanner id={batch} onClear={() => router.push("/artwork")} />}
      <ErrorBox error={list.error ?? facets.error} />
      <div className="grid gap-4 xl:grid-cols-[1fr_440px]">
        <div>
          {list.data && list.data.items.length === 0 ? (
            <Empty>{f && f.total === 0 ? "No artwork yet. Artwork appears here once art runs have made some." : "No artwork matches these filters."}</Empty>
          ) : !list.data ? (
            <Loading />
          ) : (
            <>
              <div className="mb-2 flex flex-wrap items-center gap-2 text-xs text-mute">
                {offset + 1}–{offset + list.data.items.length} of {total}
                <Button
                  small
                  tone={picking ? "gold" : "plain"}
                  onClick={() => {
                    setPicking(!picking);
                    setPicked([]);
                  }}
                >
                  {picking ? "Done selecting" : "Select several"}
                </Button>
                {picking && (
                  <Button small tone="ghost" onClick={() => setPicked(list.data?.items.map((a) => a.id) ?? [])}>
                    Select all on this page
                  </Button>
                )}
                <ReadButtons items={picked.map((id) => ({ type: "artwork", id }))} section="artwork" />
              </div>
              <div className="grid grid-cols-2 gap-3 md:grid-cols-3 2xl:grid-cols-4">
                {list.data.items.map((a) => (
                  <button
                    key={a.id}
                    onClick={() => (picking ? setPicked((p) => (p.includes(a.id) ? p.filter((x) => x !== a.id) : [...p, a.id])) : setSelected(a.id))}
                    aria-pressed={picking ? picked.includes(a.id) : undefined}
                    className={cx(
                      "relative overflow-hidden rounded-md border text-left transition",
                      (picking ? picked.includes(a.id) : selected === a.id) ? "border-gold" : "border-line hover:border-gold/60",
                    )}
                  >
                    {picking && (
                      <span className={cx("absolute left-1 top-1 z-10 rounded border px-1 text-[10px]", picked.includes(a.id) ? "border-gold bg-gold text-ink" : "border-line bg-ink/80 text-mute")}>
                        {picked.includes(a.id) ? "✓" : "select"}
                      </span>
                    )}
                    <NewBadge show={a.is_new} className="absolute right-1 top-1 z-10" />
                    <img src={assetUrl(a.thumbnail_asset_id ?? a.master_asset_id)} alt={a.title} loading="lazy" className="art-surface aspect-square w-full object-cover" />
                    <div className="space-y-1 p-2">
                      <div className="truncate text-xs">{a.title}</div>
                      <div className="flex flex-wrap gap-1">
                        <Badge tone={statusTone(a.status)}>{a.status}</Badge>
                        {needsRights(a) && <Badge tone="warn">{IP_LABEL[a.ip_basis] ?? pretty(a.ip_basis)}</Badge>}
                        {a.commercial_status !== "exploration_only" && <Badge tone={commercialTone(a.commercial_status)}>{pretty(a.commercial_status)}</Badge>}
                      </div>
                      <div className="text-[11px] text-mute">
                        art {a.artistic_score?.toFixed(1) ?? "–"} · fit {a.commercial_score?.toFixed(1) ?? "–"}
                      </div>
                    </div>
                  </button>
                ))}
              </div>
              {total > PAGE && (
                <div className="mt-3 flex gap-2">
                  <Button small disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
                    Previous
                  </Button>
                  <Button small disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>
                    Next
                  </Button>
                </div>
              )}
              <SelectionBar items={picked.map((id) => ({ kind: "artwork" as const, id }))} clear={() => setPicked([])} />
            </>
          )}
        </div>
        <div className="space-y-4">
          {selected ? (
            <>
              <Detail
                key={selected}
                id={selected}
                onChanged={() => {
                  void list.reload();
                  void facets.reload();
                }}
              />
              <ConceptPanel key={`c-${selected}`} item={{ kind: "artwork", id: selected }} title={list.data?.items.find((a) => a.id === selected)?.title ?? ""} />
            </>
          ) : (
            <Empty>Select an artwork.</Empty>
          )}
        </div>
      </div>
    </div>
  );
}

export default function ArtworkLibraryPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Library />
    </Suspense>
  );
}

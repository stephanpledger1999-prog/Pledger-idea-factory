"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { assetUrl, get, send } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { ACTION_LABEL, type HistoryEntry, type Product, type TrashItem, type Workspace } from "@/lib/brandStudio";
import { Badge, Button, Card, Empty, ErrorBox, Loading, Stat, cx, fullTime, input, when } from "@/components/ui";
import { SectionView } from "@/components/brand/Identity";

type Ctx = { w: Workspace; reload: () => void; go: (tab: string) => void };

const STEP_TAB: Record<string, string> = {
  identity: "identity",
  palette: "identity",
  typography: "identity",
  memory: "artwork",
  logo: "assets",
  artwork: "artwork",
  references: "references",
  collection: "collections",
  mockup: "products",
};

export function OverviewTab({ w, go }: Ctx) {
  const pick = (k: string) => w.sections.find((s) => s.key === k);
  const logo = w.assets.find((a) => ["primary_logo", "wordmark"].includes(a.role) && a.official?.asset_id) ?? w.assets.find((a) => a.official?.asset_id);
  const featured = w.members.filter((m) => m.featured).slice(0, 4);
  const hero = featured.length ? featured : w.members.slice(0, 4);
  const done = w.next_steps.filter((s) => s.done).length;
  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-[2fr_1fr]">
        <Card title="The brand">
          <div className="flex flex-wrap items-start gap-4">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            {logo?.official?.asset_id && <img src={assetUrl(logo.official.asset_id)} alt="Official logo" className="art-surface h-32 w-48 rounded object-contain" />}
            <div className="min-w-0 flex-1 text-sm">
              {["slogan", "philosophy", "customer"].map((k) => {
                const s = pick(k);
                return s?.content ? (
                  <div key={k} className="mb-2">
                    <div className="text-[11px] uppercase tracking-[0.14em] text-gold">{s.label}</div>
                    <SectionView s={s} c={s.content} />
                  </div>
                ) : null;
              })}
            </div>
          </div>
          {pick("palette")?.content?.swatches?.length ? (
            <div className="mt-3 flex h-8 overflow-hidden rounded border border-line">
              {pick("palette")?.content?.swatches?.map((s, i) => <div key={i} className="flex-1" style={{ background: s.hex }} title={`${s.name} ${s.hex}`} />)}
            </div>
          ) : null}
        </Card>
        <Card title={`Next steps (${done}/${w.next_steps.length})`}>
          <ul className="space-y-1 text-sm">
            {w.next_steps.map((s) => (
              <li key={s.key}>
                <button type="button" className={cx("text-left hover:text-gold", s.done && "text-mute line-through")} onClick={() => go(STEP_TAB[s.key] ?? "overview")}>
                  {s.done ? "✓" : "○"} {s.label}
                </button>
              </li>
            ))}
          </ul>
        </Card>
      </div>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        <Stat label="Artwork" value={w.members.length} />
        <Stat label="Brand assets" value={w.assets.length} />
        <Stat label="Collections" value={w.collections.length} />
        <Stat label="Products and mockups" value={w.products.length} />
        <Stat label="Locked sections" value={w.sections.filter((s) => s.locked).length} />
      </div>
      {hero.length > 0 && (
        <Card title={featured.length ? "Featured artwork" : "Artwork"}>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {hero.map((m) => (
              <Link key={m.member_id} href={`/artwork?id=${m.artwork_id}`}>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                {m.image && <img src={assetUrl(m.image)} alt={m.title} className="art-surface h-56 w-full rounded object-contain" />}
                <div className="mt-1 line-clamp-1 text-sm">{m.title}</div>
              </Link>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}

const PRODUCT_LABEL: Record<Product["kind"], string> = { showcase: "Front + back showcase", mockup: "Mockup", production_file: "Production file" };

export function ProductsTab({ w, mockups }: Ctx & { mockups?: boolean }) {
  const items = w.products.filter((p) => (mockups ? p.kind !== "production_file" : true));
  const byArt = new Map(w.members.map((m) => [m.artwork_id, m.title]));
  return (
    <Card
      title={mockups ? "Mockups" : "Products"}
      right={
        <Link href="/showcase?new=1" className="btn-gold rounded-md px-3 py-1.5 text-sm font-semibold">
          + Put a design on a product
        </Link>
      }
    >
      <p className="mb-3 text-xs text-mute">
        {mockups
          ? "Every garment mockup and front + back showcase that uses this brand's artwork."
          : "Every product made from this brand's artwork: showcases, mockups and print-ready production files."}{" "}
        To make one, open an artwork and choose Put on a product, or use the button above.
      </p>
      {!items.length ? (
        <Empty>Nothing yet. Open a piece in Artwork and choose “Put on a product”.</Empty>
      ) : (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
          {items.map((p) => (
            <Link key={`${p.kind}-${p.id}`} href={p.kind === "showcase" ? `/showcase?id=${p.id}` : `/artwork?id=${p.artwork_ids[0]}`} className="rounded-md border border-line p-2 hover:border-gold/60">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              {p.image ? <img src={assetUrl(p.image)} alt={p.name} className="art-surface h-48 w-full rounded object-contain" /> : <div className="art-surface h-48 rounded" />}
              <div className="mt-1 line-clamp-1 text-sm font-semibold">{p.name || p.product}</div>
              <div className="flex flex-wrap gap-1 text-[11px] text-mute">
                <Badge>{PRODUCT_LABEL[p.kind]}</Badge>
                {p.product && <span>{p.product}</span>}
                {p.color && <span>· {p.color}</span>}
              </div>
              <div className="line-clamp-1 text-[11px] text-mute">{p.artwork_ids.map((a) => byArt.get(a) ?? "artwork").join(", ")}</div>
            </Link>
          ))}
        </div>
      )}
    </Card>
  );
}

function describe(e: HistoryEntry): string {
  const d = e.details ?? {};
  const bits: string[] = [];
  for (const k of ["section", "version", "role", "status", "name", "action"]) if (d[k] !== undefined && d[k] !== null) bits.push(`${k}: ${String(d[k])}`);
  if (Array.isArray(d.artworks)) bits.push(`${d.artworks.length} artwork`);
  if (Array.isArray(d.sections)) bits.push(`${d.sections.length} sections`);
  return bits.join(" · ");
}

export function HistoryTab({ w }: Ctx) {
  const h = useData(() => get<HistoryEntry[]>(`/brand-studio/${w.id}/history`), [w.id]);
  if (h.loading) return <Loading />;
  return (
    <Card title="History">
      <p className="mb-2 text-xs text-mute">Every change to this brand, newest first. Identity sections and brand assets keep every version: open them to compare and restore.</p>
      <ErrorBox error={h.error} />
      <ul className="divide-y divide-line text-sm" data-testid="brand-history">
        {(h.data ?? []).map((e) => (
          <li key={e.id} className="flex flex-wrap gap-2 py-1.5">
            <span className="w-28 text-xs text-mute" title={fullTime(e.at)}>
              {when(e.at)}
            </span>
            <span className="font-medium">{ACTION_LABEL[e.action] ?? e.action}</span>
            <span className="text-xs text-mute">{describe(e)}</span>
            <span className="ml-auto text-xs text-mute">{e.actor}</span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

export function TrashList({ items, reload }: { items: TrashItem[]; reload: () => void }) {
  const { operator } = useOperator();
  const { busy, error, run } = useAction();
  const [confirm, setConfirm] = useState<string | null>(null);
  const [typed, setTyped] = useState("");
  if (!items.length) return <Empty>The trash is empty.</Empty>;
  return (
    <div>
      <ErrorBox error={error} />
      <ul className="divide-y divide-line text-sm" data-testid="trash-list">
        {items.map((t) => (
          <li key={t.id} className="flex flex-wrap items-center gap-2 py-1.5">
            <Badge>{t.kind.replace("_", " ")}</Badge>
            <span className="font-medium">{t.label}</span>
            <span className="text-xs text-mute">
              removed {when(t.removed_at)} by {t.removed_by}
            </span>
            <span className="ml-auto flex gap-1">
              <Button small disabled={busy} onClick={() => run(async () => {
                await send("POST", `/trash/${t.id}/restore`, { actor: operator });
                reload();
              })}>
                Restore
              </Button>
              <Button small tone="danger" disabled={busy} onClick={() => setConfirm(confirm === t.id ? null : t.id)}>
                Delete forever
              </Button>
            </span>
            {confirm === t.id && (
              <div className="w-full rounded-md border border-bad/60 p-2 text-xs">
                This cannot be undone. Library originals and files are kept. Type DELETE to confirm:{" "}
                <input className={input} value={typed} onChange={(e) => setTyped(e.target.value)} aria-label="Type DELETE" />{" "}
                <Button small tone="danger" disabled={typed !== "DELETE" || busy} onClick={() => run(async () => {
                  await send("POST", `/trash/${t.id}/purge`, { actor: operator, confirm: "DELETE" });
                  setConfirm(null);
                  setTyped("");
                  reload();
                })}>
                  Delete forever
                </Button>
              </div>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function SettingsTab({ w, reload }: Ctx) {
  const { operator } = useOperator();
  const router = useRouter();
  const { busy, error, run } = useAction();
  const [dup, setDup] = useState(`${w.name} copy`);
  const [showGuide, setShowGuide] = useState(false);
  return (
    <div className="space-y-4">
      <Card title="What the AI is told about this brand">
        <p className="text-xs text-mute">
          Every generation for this brand receives this brief, built from the identity sections, the official logo and hero assets, and the artwork marked in brand memory. Locked sections and locked or official assets are never changed by AI.
        </p>
        <Button small className="mt-2" onClick={() => setShowGuide(!showGuide)}>
          {showGuide ? "Hide" : "Show"} the brief
        </Button>
        {showGuide && (
          <>
            <pre className="mt-2 max-h-96 overflow-auto whitespace-pre-wrap rounded border border-line p-2 text-xs" data-testid="brand-guidance">
              {w.guidance.text || "Nothing yet."}
            </pre>
            {w.guidance.images.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-2">
                {w.guidance.images.map((i) => (
                  <figure key={i.asset_id} className="w-28 text-[11px]">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={assetUrl(i.asset_id)} alt={i.name} className="art-surface h-20 w-full rounded object-contain" />
                    <figcaption className="line-clamp-1">{i.name}</figcaption>
                  </figure>
                ))}
              </div>
            )}
          </>
        )}
      </Card>
      <Card title="Brand">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span>Status: </span>
          <Badge tone={w.status === "active" ? "ok" : "warn"}>{w.status}</Badge>
          {w.status === "active" ? (
            <Button small disabled={busy || !operator} onClick={() => run(async () => {
              await send("POST", `/brand-studio/${w.id}/status`, { actor: operator, status: "archived" });
              reload();
            })}>
              Archive
            </Button>
          ) : (
            <Button small disabled={busy || !operator} onClick={() => run(async () => {
              await send("POST", `/brand-studio/${w.id}/status`, { actor: operator, status: "active" });
              reload();
            })}>
              Restore from the archive
            </Button>
          )}
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
          <input className={input} value={dup} onChange={(e) => setDup(e.target.value)} aria-label="Name of the copy" />
          <Button small disabled={busy || dup.trim().length < 2 || !operator} onClick={() => run(async () => {
            const r = await send<{ brand_id: string }>("POST", `/brand-studio/${w.id}/duplicate`, { actor: operator, name: dup.trim() });
            router.push(`/brand-studio?id=${r.brand_id}`);
          })}>
            Duplicate brand
          </Button>
          <span className="text-xs text-mute">Copies the identity, assets and artwork links. Artwork itself is shared, never copied.</span>
        </div>
        <div className="mt-3">
          <Button small tone="danger" disabled={busy || !operator} onClick={() => run(async () => {
            await send("POST", `/brand-studio/${w.id}/trash`, { actor: operator });
            router.push("/brand-studio?trash=1");
          })}>
            Move brand to the trash
          </Button>
          <span className="ml-2 text-xs text-mute">You can restore it from the trash. Its artwork stays in the library.</span>
        </div>
        <ErrorBox error={error} />
      </Card>
      <Card title="Trash for this brand">
        <TrashList items={w.trash} reload={reload} />
      </Card>
    </div>
  );
}

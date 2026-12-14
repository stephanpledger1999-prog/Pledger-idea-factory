"use client";

import Link from "next/link";
import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { assetUrl, get, send } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { loadBrand, type BrandListItem, type TrashItem, type Workspace } from "@/lib/brandStudio";
import { Badge, Button, Card, Empty, ErrorBox, Loading, PageHeader, cx, input } from "@/components/ui";
import { IdentityTab } from "@/components/brand/Identity";
import { AssetsTab } from "@/components/brand/Assets";
import { AddArtwork, ArtworkGrid, CollectionsTab } from "@/components/brand/Artwork";
import { BuildFromDesigns } from "@/components/brand/BuildFromDesigns";
import { HistoryTab, OverviewTab, ProductsTab, SettingsTab, TrashList } from "@/components/brand/Workspace";

const TABS: [string, string][] = [
  ["overview", "Overview"],
  ["identity", "Identity"],
  ["assets", "Logos & Assets"],
  ["artwork", "Artwork"],
  ["collections", "Collections"],
  ["products", "Products"],
  ["mockups", "Mockups"],
  ["references", "References"],
  ["history", "History"],
  ["settings", "Settings"],
];

function CreateBrand({ onDone }: { onDone: (id: string) => void }) {
  const { operator } = useOperator();
  const { busy, error, run } = useAction();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [slogan, setSlogan] = useState("");
  const [direction, setDirection] = useState("");
  const [existing, setExisting] = useState<string | null>(null);
  const create = (allow = false) =>
    run(async () => {
      if (!allow) {
        const f = await get<{ brand_id: string | null }>("/brand-studio/find", { name: name.trim() });
        if (f.brand_id) {
          setExisting(f.brand_id);
          return;
        }
      }
      const r = await send<{ id: string }>("POST", "/brand-studio", { actor: operator, name: name.trim(), slogan, direction, allow_duplicate: allow });
      onDone(r.id);
    });
  if (!open)
    return (
      <Button tone="gold" onClick={() => setOpen(true)} disabled={!operator}>
        + Create a brand
      </Button>
    );
  return (
    <Card title="New brand" className="w-full">
      <div className="grid gap-2 sm:grid-cols-2">
        <input className={input} placeholder="Brand name" value={name} onChange={(e) => (setName(e.target.value), setExisting(null))} aria-label="Brand name" />
        <input className={input} placeholder="Slogan (optional)" value={slogan} onChange={(e) => setSlogan(e.target.value)} aria-label="Slogan" />
        <textarea className={cx(input, "sm:col-span-2")} rows={3} placeholder="Creative direction in your own words (optional)" value={direction} onChange={(e) => setDirection(e.target.value)} aria-label="Creative direction" />
      </div>
      {existing && (
        <div className="mt-2 rounded-md border border-warn/60 p-2 text-sm" data-testid="brand-exists">
          A brand with this name already exists.{" "}
          <Link className="underline" href={`/brand-studio?id=${existing}`}>
            Open it
          </Link>{" "}
          or{" "}
          <button type="button" className="underline" onClick={() => create(true)}>
            create a second one anyway
          </button>
          .
        </div>
      )}
      <ErrorBox error={error} />
      <div className="mt-2 flex gap-2">
        <Button tone="gold" disabled={busy || name.trim().length < 2} onClick={() => create()}>
          Create
        </Button>
        <Button tone="ghost" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
    </Card>
  );
}

function BrandList() {
  const router = useRouter();
  const params = useSearchParams();
  const [include, setInclude] = useState("active");
  const brands = useData(() => get<BrandListItem[]>("/brand-studio", { include }), [include]);
  const trashOpen = params.get("trash") === "1";
  const trash = useData(() => get<TrashItem[]>("/trash"), []);
  return (
    <>
      <PageHeader
        title="Brand Studio"
        intro="Every brand in one place: its identity, logos, artwork, collections and products. Open a brand to keep developing it."
        actions={
          <>
            <Link href="/brand-studio?build=1" className="btn-gold rounded-md px-3 py-1.5 text-sm font-semibold">
              Build from my designs
            </Link>
            <CreateBrand onDone={(id) => router.push(`/brand-studio?id=${id}`)} />
          </>
        }
      />
      <div className="mb-3 flex gap-2 text-sm">
        {[
          ["active", "Active"],
          ["archived", "Archived"],
          ["all", "All"],
        ].map(([k, v]) => (
          <button key={k} type="button" onClick={() => setInclude(k ?? "active")} className={cx("rounded-md border px-3 py-1", include === k ? "border-gold text-gold" : "border-line")}>
            {v}
          </button>
        ))}
      </div>
      {brands.loading ? (
        <Loading />
      ) : !brands.data?.length ? (
        <Empty>No brands here yet. Create one, or develop one from the Brand Incubator.</Empty>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3" data-testid="brand-list">
          {brands.data.map((b) => (
            <Link key={b.id} href={`/brand-studio?id=${b.id}`} className="rounded-lg border border-line bg-panel p-3 hover:border-gold/60">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              {b.cover_asset_id ? <img src={assetUrl(b.cover_asset_id)} alt="" className="art-surface h-40 w-full rounded object-contain" /> : <div className="art-surface h-40 rounded" />}
              <div className="mt-2 font-semibold">{b.name}</div>
              {b.slogan && <div className="text-xs text-mute">{b.slogan}</div>}
              <div className="mt-1 flex flex-wrap gap-1">
                {b.status !== "active" && <Badge tone="warn">{b.status}</Badge>}
                <Badge>{b.artwork_count} artwork</Badge>
                <Badge>{b.asset_count} assets</Badge>
              </div>
            </Link>
          ))}
        </div>
      )}
      <ErrorBox error={brands.error} />
      <details className="mt-6" open={trashOpen}>
        <summary className="cursor-pointer text-sm text-mute">Trash ({trash.data?.length ?? 0})</summary>
        <Card className="mt-2">
          <TrashList
            items={trash.data ?? []}
            reload={() => {
              void trash.reload();
              void brands.reload();
            }}
          />
        </Card>
      </details>
    </>
  );
}

function BrandWorkspace({ id }: { id: string }) {
  const router = useRouter();
  const params = useSearchParams();
  const tab = params.get("tab") ?? "overview";
  const ws = useData(() => loadBrand(id), [id]);
  const [local, setLocal] = useState<Workspace | null>(null);
  const w = local && local.id === id && ws.data ? { ...ws.data, ...local } : ws.data;
  const reload = () => {
    setLocal(null);
    void ws.reload();
  };
  const go = (t: string) => router.push(`/brand-studio?id=${id}&tab=${t}`);
  if (ws.loading && !w) return <Loading what="Opening the brand" />;
  if (!w) return <ErrorBox error={ws.error ?? "Brand not found"} />;
  const patch = (p: Partial<Workspace>) => setLocal({ ...w, ...p });
  const ctx = { w, reload, go };
  return (
    <>
      <PageHeader
        title={w.name}
        intro={
          <span>
            <Link href="/brand-studio" className="underline">
              Brand Studio
            </Link>{" "}
            · {w.status !== "active" && <Badge tone="warn">{w.status}</Badge>}{" "}
            <Link href={`/brands?id=${w.id}`} className="underline">
              Incubator record
            </Link>
          </span>
        }
        actions={
          <>
            <Button tone="gold" onClick={() => go("artwork")}>
              + Add artwork
            </Button>
          </>
        }
      />
      <nav className="mb-4 flex flex-wrap gap-1 border-b border-line" aria-label="Brand sections">
        {TABS.map(([k, v]) => (
          <button
            key={k}
            type="button"
            onClick={() => go(k)}
            className={cx("-mb-px border-b-2 px-3 py-2 text-sm", tab === k ? "border-gold text-gold" : "border-transparent text-mute hover:text-text")}
            data-testid={`tab-${k}`}
          >
            {v}
          </button>
        ))}
      </nav>
      {tab === "overview" && <OverviewTab {...ctx} />}
      {tab === "identity" && <IdentityTab w={w} onSections={(sections) => patch({ sections })} />}
      {tab === "assets" && <AssetsTab w={w} onAssets={(assets) => patch({ assets })} />}
      {tab === "references" && <AssetsTab w={w} onAssets={(assets) => patch({ assets })} references />}
      {tab === "artwork" && (
        <Card title="Artwork">
          <AddArtwork {...ctx} />
          <div className="mt-4">{w.workspace_id ? <ArtworkGrid {...ctx} members={w.members} projectId={w.workspace_id} /> : <Empty>No workspace yet.</Empty>}</div>
        </Card>
      )}
      {tab === "collections" && <CollectionsTab {...ctx} />}
      {tab === "products" && <ProductsTab {...ctx} />}
      {tab === "mockups" && <ProductsTab {...ctx} mockups />}
      {tab === "history" && <HistoryTab {...ctx} />}
      {tab === "settings" && <SettingsTab {...ctx} />}
    </>
  );
}

function Page() {
  const params = useSearchParams();
  const id = params.get("id");
  if (params.get("build") === "1") return <BuildFromDesigns />;
  return id ? <BrandWorkspace id={id} /> : <BrandList />;
}

export default function BrandStudioPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Page />
    </Suspense>
  );
}

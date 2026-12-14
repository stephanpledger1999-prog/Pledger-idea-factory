"use client";

import { useState } from "react";
import { assetUrl, send } from "@/lib/api";
import { useAction, useOperator } from "@/lib/hooks";
import { APPROVAL_LABEL, readFiles, setApproval, type AssetVersion, type BrandAsset, type Workspace } from "@/lib/brandStudio";
import { Badge, Button, Card, Empty, ErrorBox, cx, input, when } from "@/components/ui";

const ORDER = ["primary_logo", "secondary_logo", "wordmark", "emblem", "monogram", "sleeve_graphic", "neck_label", "pattern", "typography", "palette", "packaging", "hero_artwork", "other"];

function Thumb({ v, big }: { v: AssetVersion | null; big?: boolean }) {
  if (!v) return <div className={cx("art-surface flex items-center justify-center rounded border border-line text-xs text-mute", big ? "h-48" : "h-24")}>No version</div>;
  if (v.asset_id)
    // eslint-disable-next-line @next/next/no-img-element
    return <img src={assetUrl(v.asset_id)} alt="" className={cx("art-surface w-full rounded border border-line object-contain", big ? "h-48" : "h-24")} />;
  const sw = (v.data?.swatches as { hex: string; name?: string }[] | undefined) ?? [];
  if (sw.length)
    return (
      <div className={cx("flex overflow-hidden rounded border border-line", big ? "h-48" : "h-24")}>
        {sw.map((s, i) => (
          <div key={i} className="flex-1" style={{ background: s.hex }} title={`${s.name ?? ""} ${s.hex}`} />
        ))}
      </div>
    );
  return <pre className={cx("overflow-auto rounded border border-line p-2 text-[10px]", big ? "h-48" : "h-24")}>{JSON.stringify(v.data, null, 1)}</pre>;
}

function AssetCard({ a, brand, onAssets }: { a: BrandAsset; brand: string; onAssets: (x: BrandAsset[]) => void }) {
  const { operator } = useOperator();
  const { busy, error, run } = useAction();
  const [open, setOpen] = useState(false);
  const [compare, setCompare] = useState<number | null>(null);
  const [edit, setEdit] = useState(false);
  const [name, setName] = useState(a.name);
  const [preserve, setPreserve] = useState(a.preserve);
  const [owned, setOwned] = useState(false);
  const other = a.versions.find((v) => v.version === compare) ?? null;
  const replace = (files: FileList | null) =>
    files?.length &&
    void run(async () => {
      const [file] = await readFiles(files);
      onAssets((await send<{ assets: BrandAsset[] }>("POST", `/brand-studio/assets/${a.id}/versions`, { actor: operator, file, owned, note: "replaced by upload" })).assets);
    });
  return (
    <div className="rounded-md border border-line p-2" data-testid={`asset-${a.role}`}>
      <Thumb v={a.official ?? a.versions[0] ?? null} />
      <div className="mt-2 flex flex-wrap items-center gap-1">
        <span className="text-sm font-semibold">{a.name}</span>
        {a.official_version && <Badge tone="gold">Official v{a.official_version}</Badge>}
        {a.versions.length > 1 && <Badge>{a.versions.length} versions</Badge>}
        {a.status && <Badge>{APPROVAL_LABEL[a.status] ?? a.status}</Badge>}
        {a.locked && <Badge tone="warn">Locked</Badge>}
      </div>
      {a.preserve && <p className="mt-1 text-[11px] text-mute">Keep exactly: {a.preserve}</p>}
      <div className="mt-2 flex flex-wrap gap-1">
        <label className="cursor-pointer rounded-md border border-line px-2 py-1 text-xs hover:border-gold/60">
          Replace
          <input type="file" accept="image/png,image/jpeg,image/webp" className="hidden" onChange={(e) => replace(e.target.files)} />
        </label>
        <label className="flex items-center gap-1 text-[11px] text-mute" title="Say whether you own the replacement file; it is recorded with the version">
          <input type="checkbox" checked={owned} onChange={(e) => setOwned(e.target.checked)} aria-label="I own the replacement file" />I own the new file
        </label>
        <Button small tone="ghost" onClick={() => setOpen(!open)}>Versions</Button>
        <Button small tone="ghost" onClick={() => setEdit(!edit)}>Edit</Button>
        <Button
          small
          tone="ghost"
          disabled={busy}
          title={a.locked ? "Let the AI change this asset again" : "The AI won't add or change versions; you still can"}
          onClick={() =>
            void run(async () => {
              await setApproval(operator, "brand_asset", [a.id], { locked: !a.locked }, brand);
              onAssets((await send<{ assets: BrandAsset[] }>("PUT", `/brand-studio/assets/${a.id}`, { actor: operator, name: a.name })).assets);
            })
          }
        >
          {a.locked ? "Unlock" : "Lock"}
        </Button>
        <Button
          small
          tone="ghost"
          disabled={busy}
          onClick={() => void run(async () => onAssets((await send<{ assets: BrandAsset[] }>("POST", `/brand-studio/assets/${a.id}/trash`, { actor: operator })).assets))}
        >
          Remove
        </Button>
      </div>
      {edit && (
        <div className="mt-2 space-y-1">
          <input className={cx(input, "w-full")} value={name} onChange={(e) => setName(e.target.value)} aria-label="Asset name" />
          <input className={cx(input, "w-full")} value={preserve} onChange={(e) => setPreserve(e.target.value)} placeholder="What generation must keep exactly (e.g. the lettering)" />
          <Button
            small
            tone="gold"
            disabled={busy}
            onClick={() =>
              void run(async () => {
                onAssets((await send<{ assets: BrandAsset[] }>("PUT", `/brand-studio/assets/${a.id}`, { actor: operator, name, preserve })).assets);
                setEdit(false);
              })
            }
          >
            Save
          </Button>
        </div>
      )}
      {open && (
        <div className="mt-2 space-y-2 border-t border-line pt-2">
          {compare && other && (
            <div className="grid grid-cols-2 gap-2">
              <div>
                <div className="text-[10px] uppercase text-mute">Official v{a.official_version}</div>
                <Thumb v={a.official} big />
              </div>
              <div>
                <div className="text-[10px] uppercase text-mute">v{other.version}</div>
                <Thumb v={other} big />
              </div>
            </div>
          )}
          {a.versions.map((v) => (
            <div key={v.version} className="flex items-center gap-2 text-xs">
              <div className="w-12 shrink-0">
                <Thumb v={v} />
              </div>
              <div className="flex-1">
                <span className={cx(v.version === a.official_version && "text-gold")}>v{v.version}</span>{" "}
                <span className="text-mute">
                  {v.source} · {v.by} · {when(v.at)}
                  {v.width ? ` · ${v.width}×${v.height}` : ""}
                  {v.note && ` · ${v.note}`}
                </span>
              </div>
              <Button small tone="ghost" onClick={() => setCompare(compare === v.version ? null : v.version)}>Compare</Button>
              {v.version !== a.official_version && (
                <Button small disabled={busy} onClick={() => void run(async () => onAssets((await send<{ assets: BrandAsset[] }>("POST", `/brand-studio/assets/${a.id}/official`, { actor: operator, version: v.version })).assets))}>
                  Make official
                </Button>
              )}
            </div>
          ))}
          <p className="text-[11px] text-mute">Every version is kept. Only you choose the official one; the AI never replaces it.</p>
        </div>
      )}
      <ErrorBox error={error} />
    </div>
  );
}

export function AddAsset({ w, onAssets, roles, defaultRole }: { w: Workspace; onAssets: (a: BrandAsset[]) => void; roles: string[]; defaultRole?: string }) {
  const { operator } = useOperator();
  const { busy, error, run } = useAction();
  const [role, setRole] = useState(defaultRole ?? roles[0] ?? "primary_logo");
  const [name, setName] = useState("");
  const [preserve, setPreserve] = useState("");
  const [owned, setOwned] = useState(true);
  const add = (files: FileList | null) =>
    files?.length &&
    void run(async () => {
      let last: BrandAsset[] = [];
      for (const file of await readFiles(files)) {
        last = (await send<{ assets: BrandAsset[] }>("POST", `/brand-studio/${w.id}/assets`, { actor: operator, role, name: name || file.filename.replace(/\.[^.]+$/, ""), preserve, owned, file })).assets;
      }
      onAssets(last);
      setName("");
    });
  return (
    <div className="flex flex-wrap items-end gap-2 rounded-md border border-dashed border-gold/40 p-3" data-testid="add-asset">
      <label className="text-xs">
        Type
        <select className={cx(input, "mt-1 block")} value={role} onChange={(e) => setRole(e.target.value)}>
          {roles.map((r) => (
            <option key={r} value={r}>{w.asset_roles[r] ?? r}</option>
          ))}
        </select>
      </label>
      <label className="text-xs">
        Name
        <input className={cx(input, "mt-1 block w-44")} value={name} onChange={(e) => setName(e.target.value)} placeholder="Optional" />
      </label>
      <label className="flex-1 text-xs">
        Keep exactly when generating
        <input className={cx(input, "mt-1 block w-full")} value={preserve} onChange={(e) => setPreserve(e.target.value)} placeholder="e.g. the lettering and spelling" />
      </label>
      <label className="flex items-center gap-1 text-xs" title="Your own work: products made from it need no rights review">
        <input type="checkbox" checked={owned} onChange={(e) => setOwned(e.target.checked)} /> I own it
      </label>
      <label className={cx("btn-gold cursor-pointer rounded-md px-3 py-1.5 text-sm font-semibold", busy && "opacity-50")}>
        {busy ? "Uploading..." : "Upload"}
        <input type="file" multiple accept="image/png,image/jpeg,image/webp" className="hidden" disabled={busy} onChange={(e) => add(e.target.files)} data-testid="asset-file" />
      </label>
      <ErrorBox error={error} />
    </div>
  );
}

export function AssetsTab({ w, onAssets, references }: { w: Workspace; onAssets: (a: BrandAsset[]) => void; references?: boolean }) {
  const shown = w.assets.filter((a) => (references ? a.role === "reference" : a.role !== "reference"));
  const roles = references ? ["reference"] : ORDER;
  return (
    <div className="space-y-4">
      <AddAsset w={w} onAssets={onAssets} roles={roles} />
      {!shown.length && <Empty>{references ? "No reference images yet. Upload images that show the look you want." : "No brand assets yet. Upload the logo, wordmark, emblem, sleeve graphics, neck labels and more."}</Empty>}
      {roles
        .filter((r) => shown.some((a) => a.role === r))
        .map((r) => (
          <Card key={r} title={w.asset_roles[r] ?? r}>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {shown
                .filter((a) => a.role === r)
                .map((a) => (
                  <AssetCard key={a.id} a={a} brand={w.id} onAssets={onAssets} />
                ))}
            </div>
          </Card>
        ))}
    </div>
  );
}

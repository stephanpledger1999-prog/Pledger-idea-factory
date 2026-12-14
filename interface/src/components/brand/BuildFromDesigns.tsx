"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { assetUrl, get, send, type ArtworkPage } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { readFiles } from "@/lib/brandStudio";
import { Button, Card, ErrorBox, PageHeader, cx, input } from "@/components/ui";

type Item = { key: string; preview: string; file?: { filename: string; data_base64: string }; artwork_id?: string; title: string; roles: string[]; note: string };

/** The beginner path: name and purpose, your own designs with simple roles, review, save. */
export function BuildFromDesigns() {
  const router = useRouter();
  const { operator } = useOperator();
  const { busy, error, run } = useAction();
  const roles = useData(() => get<Record<string, string>>("/brand-studio-design-roles"), []);
  const [name, setName] = useState("");
  const [purpose, setPurpose] = useState("");
  const [items, setItems] = useState<Item[]>([]);
  const [owned, setOwned] = useState(true);
  const [picking, setPicking] = useState(false);
  const [q, setQ] = useState("");
  const [review, setReview] = useState(false);
  const lib = useData(() => (picking ? get<ArtworkPage>("/artwork", { q, limit: 36 }) : Promise.resolve(null)), [picking, q]);
  const add = (files: FileList | null) =>
    files?.length &&
    void run(async () => {
      const read = await readFiles(files);
      setItems([...items, ...read.map((f, i) => ({ key: `${Date.now()}-${i}`, preview: f.data_base64, file: f, title: f.filename, roles: [], note: "" }))]);
    });
  const patch = (key: string, p: Partial<Item>) => setItems(items.map((x) => (x.key === key ? { ...x, ...p } : x)));
  const toggle = (it: Item, r: string) => {
    const next = it.roles.includes(r) ? it.roles.filter((x) => x !== r) : [...it.roles, r];
    // One logo: picking it on one design takes it off the others.
    if (r === "logo" && next.includes("logo")) setItems(items.map((x) => (x.key === it.key ? { ...x, roles: next } : { ...x, roles: x.roles.filter((y) => y !== "logo") })));
    else patch(it.key, { roles: next });
  };
  const save = () =>
    run(async () => {
      const r = await send<{ brand_id: string }>("POST", "/brand-studio/build-from-designs", {
        actor: operator,
        name: name.trim(),
        purpose,
        owned,
        items: items.map((i) => ({ file: i.file, artwork_id: i.artwork_id, roles: i.roles, note: i.note })),
      });
      router.push(`/brand-studio?id=${r.brand_id}`);
    });
  const labels = roles.data ?? {};
  return (
    <>
      <PageHeader title="Build a brand from my designs" intro="Name it, add your own designs, tell us what each one is for, then review and save. If a brand with this name exists, it is developed instead of a second one being made." />
      <Card title="1. Name and purpose">
        <div className="grid gap-2 sm:grid-cols-2">
          <input className={input} placeholder="Brand name" value={name} onChange={(e) => setName(e.target.value)} aria-label="Brand name" />
          <textarea className={input} rows={2} placeholder="What is it about? (optional)" value={purpose} onChange={(e) => setPurpose(e.target.value)} aria-label="Purpose" />
        </div>
      </Card>
      <Card title="2. Your designs" className="mt-4">
        <div className="flex flex-wrap gap-2">
          <label className="btn-gold cursor-pointer rounded-md px-3 py-1.5 text-sm font-semibold">
            + Upload designs
            <input type="file" multiple accept="image/png,image/jpeg,image/webp" className="hidden" onChange={(e) => add(e.target.files)} data-testid="design-files" />
          </label>
          <Button onClick={() => setPicking(!picking)}>+ Choose from the library</Button>
          <label className="flex items-center gap-1 text-sm">
            <input type="checkbox" checked={owned} onChange={(e) => setOwned(e.target.checked)} /> These are our own designs
          </label>
        </div>
        {picking && (
          <div className="mt-3">
            <input className={cx(input, "w-full")} placeholder="Search the library" value={q} onChange={(e) => setQ(e.target.value)} />
            <div className="mt-2 grid max-h-72 grid-cols-4 gap-2 overflow-auto sm:grid-cols-8">
              {lib.data?.items.map((a) => {
                const img = a.thumbnail_asset_id ?? a.master_asset_id;
                return (
                  <button key={a.id} type="button" className="rounded border border-line p-1 text-[11px] disabled:opacity-40" disabled={items.some((x) => x.artwork_id === a.id)} onClick={() => setItems([...items, { key: a.id, preview: img ? assetUrl(img) : "", artwork_id: a.id, title: a.title, roles: [], note: "" }])}>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    {img && <img src={assetUrl(img)} alt="" className="art-surface h-16 w-full object-contain" />}
                    <span className="line-clamp-1">{a.title}</span>
                  </button>
                );
              })}
            </div>
          </div>
        )}
        <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {items.map((it) => (
            <div key={it.key} className="rounded-md border border-line p-2" data-testid="design-item">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={it.preview} alt="" className="art-surface h-48 w-full rounded object-contain" />
              <div className="mt-1 line-clamp-1 text-sm font-semibold">{it.title}</div>
              <div className="mt-1 flex flex-wrap gap-1">
                {Object.entries(labels).map(([k, v]) => (
                  <button key={k} type="button" onClick={() => toggle(it, k)} className={cx("rounded-full border px-2 py-0.5 text-xs", it.roles.includes(k) ? "border-gold bg-gold/15 text-gold" : "border-line")} aria-pressed={it.roles.includes(k)}>
                    {v}
                  </button>
                ))}
              </div>
              <input className={cx(input, "mt-2 w-full")} placeholder="Note (optional)" value={it.note} onChange={(e) => patch(it.key, { note: e.target.value })} aria-label="Note" />
              <Button small tone="danger" className="mt-2" onClick={() => setItems(items.filter((x) => x.key !== it.key))}>
                Remove
              </Button>
            </div>
          ))}
        </div>
      </Card>
      <Card title="3. Review and save" className="mt-4">
        {!review ? (
          <Button tone="gold" disabled={name.trim().length < 2 || !items.length || !operator} onClick={() => setReview(true)}>
            Review
          </Button>
        ) : (
          <div className="space-y-2 text-sm" data-testid="design-review">
            <p>
              <b>{name}</b>: {items.length} design{items.length > 1 ? "s" : ""}.
            </p>
            <ul className="list-disc pl-5">
              {items.map((i) => (
                <li key={i.key}>
                  {i.title}: {i.roles.length ? i.roles.map((r) => labels[r] ?? r).join(", ") : "general reference"}
                  {i.note && ` (${i.note})`}
                </li>
              ))}
            </ul>
            {!items.some((i) => i.roles.includes("logo")) && <p className="text-warn">No logo chosen yet. You can add it later under Logos & Assets; brand development waits for one.</p>}
            <div className="flex gap-2">
              <Button tone="gold" disabled={busy} onClick={save}>
                Save the brand
              </Button>
              <Button tone="ghost" onClick={() => setReview(false)}>
                Back
              </Button>
            </div>
          </div>
        )}
        <ErrorBox error={error} />
      </Card>
    </>
  );
}

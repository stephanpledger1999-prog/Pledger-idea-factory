"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type DragEvent } from "react";
import { assetUrl, get, send, type ArtworkPage } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import {
  APPROVAL_LABEL,
  bulk,
  readFiles,
  setApproval,
  type Collection,
  type Member,
  type Workspace,
} from "@/lib/brandStudio";
import {
  Badge,
  Button,
  Card,
  Empty,
  ErrorBox,
  cx,
  input,
} from "@/components/ui";
import { DevelopPanel } from "@/components/brand/Develop";
import { PrintLayoutPanel } from "@/components/brand/PrintLayout";

/** Drag payload: member ids (of the project the drag started in) plus that project. */
const DRAG = "application/x-brand-members";

type Ctx = { w: Workspace; reload: () => void };

/** Upload or import artwork into the brand (and optionally a collection). */
export function AddArtwork({
  w,
  reload,
  collectionId,
}: Ctx & { collectionId?: string }) {
  const { operator } = useOperator();
  const { busy, error, run } = useAction();
  const [open, setOpen] = useState<"" | "upload" | "library">("");
  const [owned, setOwned] = useState(true);
  const [role, setRole] = useState("supporting");
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const lib = useData(
    () =>
      open === "library"
        ? get<ArtworkPage>("/artwork", { q, limit: 48 })
        : Promise.resolve(null),
    [open, q],
  );
  // Already in the destination: the collection when adding to one, else the brand.
  const dest = collectionId ? w.collections.find((c) => c.id === collectionId) : undefined;
  const inBrand = new Set<string | null>(dest ? dest.artwork_ids : w.members.map((m) => m.artwork_id));
  const upload = (files: FileList | null) =>
    files?.length &&
    void run(async () => {
      await send("POST", `/brand-studio/${w.id}/artwork/upload`, {
        actor: operator,
        files: await readFiles(files),
        collection_id: collectionId,
        role,
        owned,
      });
      setOpen("");
      reload();
    });
  const importPicked = () =>
    run(async () => {
      await send("POST", `/brand-studio/${w.id}/artwork`, {
        actor: operator,
        artwork_ids: picked,
        collection_id: collectionId,
        role,
      });
      setPicked([]);
      setOpen("");
      reload();
    });
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-2">
        <Button
          tone="gold"
          onClick={() => setOpen(open === "upload" ? "" : "upload")}
          disabled={!operator}
        >
          + Upload artwork
        </Button>
        <Button
          onClick={() => setOpen(open === "library" ? "" : "library")}
          disabled={!operator}
        >
          + Add from the library
        </Button>
      </div>
      {open && (
        <div className="rounded-md border border-line p-3 text-sm">
          <div className="flex flex-wrap items-center gap-3">
            <label className="flex items-center gap-1">
              Use in brand memory as
              <select
                className={input}
                value={role}
                onChange={(e) => setRole(e.target.value)}
              >
                {Object.entries(w.memory_roles).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
            </label>
            {open === "upload" && (
              <label className="flex items-center gap-1">
                <input
                  type="checkbox"
                  checked={owned}
                  onChange={(e) => setOwned(e.target.checked)}
                />{" "}
                This is our own original artwork
              </label>
            )}
          </div>
          {open === "upload" ? (
            <label className="mt-3 block cursor-pointer rounded-md border border-dashed border-gold/60 p-6 text-center hover:bg-gold/5">
              {busy
                ? "Uploading..."
                : "Choose images (several at once is fine). Originals are kept exactly as uploaded."}
              <input
                data-testid="brand-artwork-file"
                type="file"
                multiple
                accept="image/png,image/jpeg,image/webp"
                className="hidden"
                onChange={(e) => upload(e.target.files)}
              />
            </label>
          ) : (
            <div className="mt-3">
              <input
                className={cx(input, "w-full")}
                placeholder="Search the library"
                value={q}
                onChange={(e) => setQ(e.target.value)}
              />
              <div className="mt-2 grid max-h-96 grid-cols-3 gap-2 overflow-auto sm:grid-cols-6">
                {lib.data?.items.map((a) => {
                  const on = picked.includes(a.id);
                  const img = a.thumbnail_asset_id ?? a.master_asset_id;
                  return (
                    <button
                      key={a.id}
                      type="button"
                      disabled={inBrand.has(a.id)}
                      onClick={() =>
                        setPicked(
                          on
                            ? picked.filter((x) => x !== a.id)
                            : [...picked, a.id],
                        )
                      }
                      className={cx(
                        "rounded border p-1 text-left text-[11px] disabled:opacity-40",
                        on ? "border-gold" : "border-line",
                      )}
                      title={
                        inBrand.has(a.id) ? "Already in this brand" : a.title
                      }
                    >
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      {img && (
                        <img
                          src={assetUrl(img)}
                          alt=""
                          className="art-surface h-20 w-full object-contain"
                        />
                      )}
                      <span className="line-clamp-1">{a.title}</span>
                    </button>
                  );
                })}
              </div>
              <Button
                className="mt-2"
                tone="gold"
                disabled={!picked.length || busy}
                onClick={importPicked}
              >
                Add {picked.length || ""} to the brand
              </Button>
            </div>
          )}
          <ErrorBox error={error} />
        </div>
      )}
    </div>
  );
}

/** A grid of artwork with bulk selection, a context menu, drag to collections and drag to reorder. */
export function ArtworkGrid({
  w,
  reload,
  members,
  projectId,
  collection,
}: Ctx & { members: Member[]; projectId: string; collection?: Collection }) {
  const { operator } = useOperator();
  const router = useRouter();
  const { busy, error, run } = useAction();
  const [sel, setSel] = useState<string[]>([]);
  const [menu, setMenu] = useState<string | null>(null);
  const [filter, setFilter] = useState("");
  const [develop, setDevelop] = useState<Member | null>(null);
  const [layout, setLayout] = useState<Member | null>(null);
  const supplied = (m: Member) => m.supplied ?? false;
  const shown = members.filter(
    (m) =>
      !filter ||
      m.role === filter ||
      (filter === "featured" && m.featured) ||
      (filter === "supplied" && supplied(m)) ||
      (filter === "renders" && !supplied(m)),
  );
  const ids = (m: Member) => (sel.includes(m.member_id) ? sel : [m.member_id]);
  const act = (
    memberIds: string[],
    action: string,
    extra: Record<string, unknown> = {},
  ) =>
    run(async () => {
      await bulk(operator, projectId, memberIds, action, extra);
      setSel([]);
      setMenu(null);
      reload();
    });
  const approve = (
    memberIds: string[],
    body: { status?: string; locked?: boolean },
  ) =>
    run(async () => {
      const arts = members
        .filter((m) => memberIds.includes(m.member_id) && m.artwork_id)
        .map((m) => m.artwork_id as string);
      if (arts.length) await setApproval(operator, "artwork", arts, body, w.id);
      setMenu(null);
      reload();
    });
  const onDragStart = (e: DragEvent, m: Member) =>
    e.dataTransfer.setData(
      DRAG,
      JSON.stringify({ project: projectId, ids: ids(m) }),
    );
  const onDropOn = (e: DragEvent, target: Member) => {
    const raw = e.dataTransfer.getData(DRAG);
    if (!raw) return;
    e.preventDefault();
    const d = JSON.parse(raw) as { project: string; ids: string[] };
    if (d.project !== projectId) return;
    const order = members
      .map((m) => m.member_id)
      .filter((x) => !d.ids.includes(x));
    order.splice(order.indexOf(target.member_id), 0, ...d.ids);
    void act(order, "order");
  };
  const others = w.collections.filter((c) => c.id !== collection?.id);
  const roleNames = w.memory_roles;
  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
        <select
          className={input}
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          aria-label="Show"
        >
          <option value="">All artwork ({members.length})</option>
          <option value="featured">Featured</option>
          <option value="supplied">Supplied by you</option>
          <option value="renders">New renders</option>
          {Object.entries(roleNames).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
        <Button
          small
          tone="ghost"
          onClick={() =>
            setSel(
              sel.length === shown.length ? [] : shown.map((m) => m.member_id),
            )
          }
        >
          {sel.length === shown.length && shown.length
            ? "Select none"
            : "Select all"}
        </Button>
        {sel.length > 0 && (
          <BulkBar
            w={w}
            count={sel.length}
            busy={busy}
            others={others}
            inCollection={!!collection}
            onAction={(action, extra) => act(sel, action, extra)}
            onApproval={(body) => approve(sel, body)}
          />
        )}
      </div>
      <ErrorBox error={error} />
      {!shown.length ? (
        <Empty>
          No artwork here yet. Use Upload artwork or Add from the library.
        </Empty>
      ) : (
        <div
          className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4"
          data-testid="brand-artwork-grid"
        >
          {shown.map((m) => (
            <div
              key={m.member_id}
              draggable
              onDragStart={(e) => onDragStart(e, m)}
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => onDropOn(e, m)}
              onContextMenu={(e) => {
                e.preventDefault();
                setMenu(m.member_id);
              }}
              className={cx(
                "relative rounded-md border p-2",
                sel.includes(m.member_id) ? "border-gold" : "border-line",
              )}
              data-testid="brand-artwork"
            >
              <input
                type="checkbox"
                aria-label={`Select ${m.title}`}
                className="absolute left-3 top-3 z-10 h-4 w-4"
                checked={sel.includes(m.member_id)}
                onChange={() =>
                  setSel(
                    sel.includes(m.member_id)
                      ? sel.filter((x) => x !== m.member_id)
                      : [...sel, m.member_id],
                  )
                }
              />
              <button
                type="button"
                aria-label="More"
                className="absolute right-3 top-3 z-10 rounded bg-ink/80 px-2 text-sm"
                onClick={() =>
                  setMenu(menu === m.member_id ? null : m.member_id)
                }
              >
                ⋯
              </button>
              <Link href={m.artwork_id ? `/artwork?id=${m.artwork_id}` : "#"}>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                {m.image ? (
                  <img
                    src={assetUrl(m.image)}
                    alt={m.title}
                    className="art-surface h-56 w-full rounded object-contain"
                  />
                ) : (
                  <div className="art-surface h-56 rounded" />
                )}
              </Link>
              <div className="mt-1 line-clamp-1 text-sm font-semibold">
                {m.title}
              </div>
              <div className="mt-1 flex flex-wrap gap-1">
                {m.featured && <Badge tone="gold">Featured</Badge>}
                <Badge tone={supplied(m) ? "ok" : "plain"}>
                  {supplied(m) ? "Supplied" : "New render"}
                </Badge>
                {m.role !== "supporting" && (
                  <Badge>{roleNames[m.role] ?? m.role}</Badge>
                )}
                {m.approval && (
                  <Badge
                    tone={
                      m.approval === "rejected"
                        ? "bad"
                        : ["approved", "official", "production_ready"].includes(
                              m.approval,
                            )
                          ? "ok"
                          : "plain"
                    }
                  >
                    {APPROVAL_LABEL[m.approval] ?? m.approval}
                  </Badge>
                )}
                {m.locked && <Badge tone="warn">Locked</Badge>}
              </div>
              {menu === m.member_id && (
                <div
                  className="absolute right-2 top-10 z-20 w-60 space-y-1 rounded-md border border-line bg-panel p-2 text-xs shadow-lg"
                  data-testid="artwork-menu"
                >
                  {m.artwork_id && (
                    <>
                      <button
                        type="button"
                        className="block w-full rounded px-2 py-1 text-left font-semibold text-gold hover:bg-gold/10"
                        onClick={() => (setDevelop(m), setMenu(null))}
                      >
                        Develop for the brand (next scene, pose, finish)
                      </button>
                      <button
                        type="button"
                        className="block w-full rounded px-2 py-1 text-left hover:bg-gold/10"
                        onClick={() => (setLayout(m), setMenu(null))}
                      >
                        Make print layout (logo as its own layer)
                      </button>
                      <Link
                        className="block rounded px-2 py-1 hover:bg-gold/10"
                        href={`/artwork?id=${m.artwork_id}`}
                      >
                        Open, redo or make variations
                      </Link>
                      <button
                        type="button"
                        className="block w-full rounded px-2 py-1 text-left hover:bg-gold/10"
                        onClick={() =>
                          void run(async () => {
                            // The brand's own design, so its rules and locks apply to the edit.
                            const d = await send<{ design_id: string }>("POST", `/brand-studio/${w.id}/design`, {
                              actor: operator,
                              artwork_id: m.artwork_id,
                            });
                            router.push(`/studio?design=${d.design_id}&step=edit`);
                          })
                        }
                      >
                        Edit layers or change an area
                      </button>
                      <Link
                        className="block rounded px-2 py-1 hover:bg-gold/10"
                        href={`/showcase?new=1&artwork=${m.artwork_id}&side=front`}
                      >
                        Put on a product
                      </Link>
                    </>
                  )}
                  <button
                    type="button"
                    className="block w-full rounded px-2 py-1 text-left hover:bg-gold/10"
                    onClick={() =>
                      act(ids(m), m.featured ? "unfeature" : "feature")
                    }
                  >
                    {m.featured ? "Unfeature" : "Feature"}
                  </button>
                  <label className="block px-2 py-1">
                    Brand memory:{" "}
                    <select
                      className={input}
                      value={m.role}
                      onChange={(e) =>
                        act(ids(m), "role", { role: e.target.value })
                      }
                    >
                      {Object.entries(roleNames).map(([k, v]) => (
                        <option key={k} value={k}>
                          {v}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="block px-2 py-1">
                    Status:{" "}
                    <select
                      className={input}
                      value={m.approval ?? ""}
                      onChange={(e) =>
                        e.target.value &&
                        approve(ids(m), { status: e.target.value })
                      }
                    >
                      <option value="">Choose</option>
                      {w.approval_statuses.map((s) => (
                        <option key={s} value={s}>
                          {APPROVAL_LABEL[s] ?? s}
                        </option>
                      ))}
                    </select>
                  </label>
                  <button
                    type="button"
                    className="block w-full rounded px-2 py-1 text-left hover:bg-gold/10"
                    onClick={() => approve(ids(m), { locked: !m.locked })}
                  >
                    {m.locked
                      ? "Unlock (AI may change it)"
                      : "Lock (AI may not change it)"}
                  </button>
                  {others.map((c) => (
                    <div key={c.id} className="flex gap-1 px-2">
                      <button
                        type="button"
                        className="flex-1 rounded py-1 text-left hover:bg-gold/10"
                        onClick={() => act(ids(m), "copy", { target_id: c.id })}
                      >
                        Add to {c.name}
                      </button>
                      {collection && (
                        <button
                          type="button"
                          className="rounded px-1 hover:bg-gold/10"
                          onClick={() =>
                            act(ids(m), "move", { target_id: c.id })
                          }
                        >
                          Move
                        </button>
                      )}
                    </div>
                  ))}
                  {collection && (
                    <button
                      type="button"
                      className="block w-full rounded px-2 py-1 text-left hover:bg-gold/10"
                      onClick={() =>
                        run(async () => {
                          await send("PUT", `/collections/${collection.id}`, {
                            actor: operator,
                            cover_artwork_id: m.artwork_id,
                          });
                          setMenu(null);
                          reload();
                        })
                      }
                    >
                      Use as the cover
                    </button>
                  )}
                  <button
                    type="button"
                    className="block w-full rounded px-2 py-1 text-left text-bad hover:bg-bad/10"
                    onClick={() => act(ids(m), "remove")}
                  >
                    {collection
                      ? "Remove from this collection"
                      : "Remove from the brand"}{" "}
                    (kept in the library, undo from the trash)
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
      {layout && (
        <PrintLayoutPanel
          key={layout.member_id}
          w={w}
          piece={layout}
          onClose={() => setLayout(null)}
        />
      )}
      {develop && (
        <DevelopPanel
          key={develop.member_id}
          w={w}
          piece={develop}
          onClose={() => setDevelop(null)}
        />
      )}
      <p className="mt-2 text-[11px] text-mute">
        Tip: drag a picture onto another to reorder, or onto a collection to add
        it there. Right-click for more.
      </p>
    </div>
  );
}

function BulkBar({
  w,
  count,
  busy,
  others,
  inCollection,
  onAction,
  onApproval,
}: {
  w: Workspace;
  count: number;
  busy: boolean;
  others: Collection[];
  inCollection: boolean;
  onAction: (action: string, extra?: Record<string, unknown>) => void;
  onApproval: (body: { status?: string; locked?: boolean }) => void;
}) {
  return (
    <span
      className="flex flex-wrap items-center gap-1 rounded-md border border-gold/50 px-2 py-1"
      data-testid="bulk-bar"
    >
      <b>{count} selected</b>
      <Button small disabled={busy} onClick={() => onAction("feature")}>
        Feature
      </Button>
      <select
        className={input}
        defaultValue=""
        onChange={(e) =>
          e.target.value && onAction("role", { role: e.target.value })
        }
        aria-label="Brand memory"
      >
        <option value="">Brand memory...</option>
        {Object.entries(w.memory_roles).map(([k, v]) => (
          <option key={k} value={k}>
            {v}
          </option>
        ))}
      </select>
      <select
        className={input}
        defaultValue=""
        onChange={(e) =>
          e.target.value && onApproval({ status: e.target.value })
        }
        aria-label="Status"
      >
        <option value="">Status...</option>
        {w.approval_statuses.map((s) => (
          <option key={s} value={s}>
            {APPROVAL_LABEL[s] ?? s}
          </option>
        ))}
      </select>
      {others.length > 0 && (
        <select
          className={input}
          defaultValue=""
          onChange={(e) =>
            e.target.value && onAction("copy", { target_id: e.target.value })
          }
          aria-label="Add to collection"
        >
          <option value="">Add to collection...</option>
          {others.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      )}
      {inCollection && others.length > 0 && (
        <select
          className={input}
          defaultValue=""
          onChange={(e) =>
            e.target.value && onAction("move", { target_id: e.target.value })
          }
          aria-label="Move to collection"
        >
          <option value="">Move to...</option>
          {others.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      )}
      <Button
        small
        tone="danger"
        disabled={busy}
        onClick={() => onAction("remove")}
      >
        Remove
      </Button>
    </span>
  );
}

/** Collections: nested folders of artwork, with drop targets, covers, rename, merge and trash. */
export function CollectionsTab({ w, reload }: Ctx) {
  const { operator } = useOperator();
  const { busy, error, run } = useAction();
  const [open, setOpen] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [parent, setParent] = useState("");
  const [desc, setDesc] = useState("");
  const [over, setOver] = useState<string | null>(null);
  const byArt = new Map(w.members.map((m) => [m.artwork_id, m]));
  const create = () =>
    run(async () => {
      await send("POST", `/brand-studio/${w.id}/collections`, {
        actor: operator,
        name: name.trim(),
        description: desc,
        parent_id: parent || undefined,
      });
      setName("");
      setDesc("");
      reload();
    });
  const drop = (e: DragEvent, c: Collection) => {
    setOver(null);
    const raw = e.dataTransfer.getData(DRAG);
    if (!raw) return;
    e.preventDefault();
    const d = JSON.parse(raw) as { project: string; ids: string[] };
    if (d.project === c.id) return; // dropped on its own collection: nothing to do
    void run(async () => {
      await bulk(
        operator,
        d.project,
        d.ids,
        d.project === w.workspace_id ? "copy" : "move",
        { target_id: c.id },
      );
      reload();
    });
  };
  const current = w.collections.find((c) => c.id === open);
  const depth = (c: Collection): number =>
    c.parent_id
      ? 1 +
        depth(
          w.collections.find((x) => x.id === c.parent_id) ?? {
            ...c,
            parent_id: null,
          },
        )
      : 0;
  return (
    <div className="space-y-4">
      <Card title="Collections">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {w.collections.map((c) => (
            <div
              key={c.id}
              onDragOver={(e) => {
                e.preventDefault();
                setOver(c.id);
              }}
              onDragLeave={() => setOver(null)}
              onDrop={(e) => drop(e, c)}
              className={cx(
                "cursor-pointer rounded-md border p-2",
                open === c.id
                  ? "border-gold"
                  : over === c.id
                    ? "border-gold bg-gold/10"
                    : "border-line",
              )}
              style={{ marginLeft: depth(c) * 16 }}
              role="button"
              tabIndex={0}
              aria-expanded={open === c.id}
              onClick={() => setOpen(open === c.id ? null : c.id)}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  setOpen(open === c.id ? null : c.id);
                }
              }}
              data-testid="brand-collection"
            >
              {/* eslint-disable-next-line @next/next/no-img-element */}
              {(c.cover_asset_id ??
              byArt.get(c.artwork_ids[0] ?? null)?.image) ? (
                <img
                  src={assetUrl(
                    (c.cover_asset_id ??
                      byArt.get(c.artwork_ids[0] ?? null)?.image) as string,
                  )}
                  alt=""
                  className="art-surface h-32 w-full rounded object-contain"
                />
              ) : (
                <div className="art-surface h-32 rounded" />
              )}
              <div className="mt-1 text-sm font-semibold">
                {c.parent_id && "↳ "}
                {c.name}
              </div>
              <div className="text-xs text-mute">
                {c.artwork_ids.length} artwork
                {c.description ? ` · ${c.description}` : ""}
              </div>
            </div>
          ))}
          <div className="rounded-md border border-dashed border-line p-2 text-sm">
            <div className="font-semibold">New collection</div>
            <input
              className={cx(input, "mt-1 w-full")}
              placeholder="Name, e.g. Chapter II: Heartbreak"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
            <input
              className={cx(input, "mt-1 w-full")}
              placeholder="Description (optional)"
              value={desc}
              onChange={(e) => setDesc(e.target.value)}
            />
            <select
              className={cx(input, "mt-1 w-full")}
              value={parent}
              onChange={(e) => setParent(e.target.value)}
            >
              <option value="">Top level</option>
              {w.collections.map((c) => (
                <option key={c.id} value={c.id}>
                  Inside {c.name}
                </option>
              ))}
            </select>
            <Button
              className="mt-2"
              tone="gold"
              disabled={name.trim().length < 2 || busy || !operator}
              onClick={create}
            >
              + Create collection
            </Button>
          </div>
        </div>
        <ErrorBox error={error} />
      </Card>
      {current && (
        <CollectionDetail key={current.id} w={w} reload={reload} c={current} />
      )}
    </div>
  );
}

function CollectionDetail({ w, reload, c }: Ctx & { c: Collection }) {
  const { operator } = useOperator();
  const { busy, error, run } = useAction();
  const [name, setName] = useState(c.name);
  const [desc, setDesc] = useState(c.description);
  const [parent, setParent] = useState(c.parent_id ?? "");
  const [merge, setMerge] = useState("");
  const byArt = new Map(w.members.map((m) => [m.artwork_id, m]));
  const members: Member[] = c.artwork_ids.map((a, i) => {
    const m = byArt.get(a);
    return {
      ...(m as Member),
      artwork_id: a,
      member_id: c.member_ids[i] ?? a,
      title: m?.title ?? c.member_titles[i] ?? "Artwork",
      image: m?.image ?? c.member_images[i] ?? null,
      role: c.member_roles[i] ?? "supporting",
      featured: c.member_featured[i] ?? false,
    };
  });
  const save = () =>
    run(async () => {
      await send("PUT", `/collections/${c.id}`, {
        actor: operator,
        name: name.trim(),
        description: desc,
        ...(parent ? { parent_id: parent } : { clear_parent: true }),
      });
      reload();
    });
  return (
    <Card
      title={c.name}
      right={
        <span className="text-xs text-mute">
          Removing artwork here never deletes it from the brand or the library.
        </span>
      }
    >
      <div className="grid gap-2 sm:grid-cols-3">
        <input
          className={input}
          value={name}
          onChange={(e) => setName(e.target.value)}
          aria-label="Collection name"
        />
        <input
          className={input}
          value={desc}
          onChange={(e) => setDesc(e.target.value)}
          placeholder="Description"
          aria-label="Collection description"
        />
        <select
          className={input}
          value={parent}
          onChange={(e) => setParent(e.target.value)}
          aria-label="Inside"
        >
          <option value="">Top level</option>
          {w.collections
            .filter((x) => x.id !== c.id)
            .map((x) => (
              <option key={x.id} value={x.id}>
                Inside {x.name}
              </option>
            ))}
        </select>
      </div>
      <div className="mt-2 flex flex-wrap gap-2">
        <Button small tone="gold" disabled={busy} onClick={save}>
          Save
        </Button>
        <select
          className={input}
          value={merge}
          onChange={(e) => setMerge(e.target.value)}
          aria-label="Merge"
        >
          <option value="">Merge another collection into this one...</option>
          {w.collections
            .filter((x) => x.id !== c.id)
            .map((x) => (
              <option key={x.id} value={x.id}>
                {x.name}
              </option>
            ))}
        </select>
        {merge && (
          <Button
            small
            disabled={busy}
            onClick={() =>
              run(async () => {
                await send("POST", `/collections/${c.id}/merge`, {
                  actor: operator,
                  source_ids: [merge],
                });
                setMerge("");
                reload();
              })
            }
          >
            Merge
          </Button>
        )}
        <Button
          small
          tone="danger"
          disabled={busy}
          onClick={() =>
            run(async () => {
              await send("POST", `/collections/${c.id}/trash`, {
                actor: operator,
              });
              reload();
            })
          }
        >
          Move collection to the trash
        </Button>
      </div>
      <ErrorBox error={error} />
      <div className="mt-3">
        <AddArtwork w={w} reload={reload} collectionId={c.id} />
      </div>
      <div className="mt-3">
        <ArtworkGrid
          w={w}
          reload={reload}
          members={members}
          projectId={c.id}
          collection={c}
        />
      </div>
    </Card>
  );
}

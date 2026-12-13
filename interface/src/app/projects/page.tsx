"use client";

import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { assetUrl, get, send, type ArtworkPage, type Capabilities, type IdeaPage, type ProjectDetail, type ProjectMember, type ProjectSummary, type Proposal } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { GenerationControl } from "@/components/GenerationControl";
import { JobForm } from "@/components/Jobs";
import { ProfileCard } from "@/components/Profile";
import { RuleEditor } from "@/components/Rules";
import { EquipmentRestrictions } from "@/components/EquipmentSelection";
import { RunList } from "@/components/Runs";
import { ProjectDirectionCard } from "@/components/DirectionCreate";
import { GroupDnaCard } from "@/components/Dna";
import { BatchBanner, FollowButton, NavCount, NewBadge, ReadButtons } from "@/components/Notify";
import { useBatchIds, useMarkOpened, useNotify, useUnread } from "@/lib/notify";
import { Badge, Button, Card, Empty, ErrorBox, Loading, PageHeader, cx, input, when } from "@/components/ui";

const ROLES = ["primary", "style", "subject", "character", "composition", "color", "supporting", "excluded"] as const;
const ROLE_HELP: Record<string, string> = {
  primary: "the main reference",
  style: "borrow the style",
  subject: "borrow the subject",
  character: "keep this character consistent",
  composition: "borrow the layout",
  color: "borrow the palette",
  supporting: "background inspiration",
  excluded: "kept in the project, never used as a reference",
};
const KINDS = ["project", "album", "board", "collection"] as const;

function Thumb({ id, alt }: { id: string | null | undefined; alt: string }) {
  return id ? (
    <img src={assetUrl(id)} alt={alt} loading="lazy" className="art-surface aspect-square w-full object-cover" />
  ) : (
    <div className="flex aspect-square w-full items-center justify-center bg-ink text-[11px] text-mute">{alt}</div>
  );
}

function ProjectTile({ p, isNew }: { p: ProjectSummary; isNew: boolean }) {
  const { summary } = useNotify();
  const fresh = summary?.projects[p.id] ?? 0;
  return (
    <Link href={`/projects?id=${p.id}`} className="overflow-hidden rounded-md border border-line transition hover:border-gold/60" data-testid="project-tile">
      <div className="grid grid-cols-2 gap-px bg-line">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="bg-ink">
            {p.preview_asset_ids[i] ? <img src={assetUrl(p.preview_asset_ids[i])} alt="" loading="lazy" className="art-surface aspect-square w-full object-cover" /> : <div className="aspect-square" />}
          </div>
        ))}
      </div>
      <div className="space-y-1 p-2">
        <div className="flex items-center gap-1 truncate text-sm">
          <NewBadge show={isNew} />
          <span className="truncate">{p.name}</span>
          {fresh > 0 && (
            <span className="ml-auto shrink-0 text-[11px] text-gold" title="New items for you in this project">
              {fresh} new
            </span>
          )}
        </div>
        <div className="flex flex-wrap gap-1 text-[11px] text-mute">
          <Badge>{p.kind}</Badge>
          {p.brand_name && <Badge tone="gold">{p.brand_name}</Badge>}
          {p.pending_count > 0 && <Badge tone="warn">{p.pending_count} to review</Badge>}
          {p.autonomy_enabled && <Badge tone="ok">autonomous</Badge>}
          <span>
            {p.member_count} items · {when(p.updated_at)}
          </span>
        </div>
        {p.generation_failed && (
          <p className="line-clamp-3 text-[11px] text-bad" data-testid="generation-failed">
            {p.generation_failed}
          </p>
        )}
        {p.description && <p className="line-clamp-2 text-[11px] text-mute">{p.description}</p>}
      </div>
    </Link>
  );
}

function Proposals({ onAccepted }: { onAccepted: () => void }) {
  const { operator } = useOperator();
  const list = useData(() => get<Proposal[]>("/proposals"), []);
  const act = useAction();
  const decide = (id: string, d: "accept" | "dismiss") =>
    act.run(async () => {
      list.setData(await send<Proposal[]>("POST", `/proposals/${id}/${d}`, { actor: operator }));
      if (d === "accept") onAccepted();
    });
  return (
    <Card
      title="Suggested by the factory"
      right={
        <Button small disabled={!operator || act.busy} onClick={() => act.run(async () => list.setData(await send<Proposal[]>("POST", "/proposals/refresh", { actor: operator })))}>
          Look for groupings
        </Button>
      }
    >
      <ErrorBox error={act.error ?? list.error} />
      {list.data?.length === 0 && <p className="text-xs text-mute">No suggestions. The factory proposes projects from artwork that shares subjects, styles and themes; nothing is moved until you accept.</p>}
      <ul className="space-y-2 text-sm">
        {list.data?.map((p) => (
          <li key={p.id} className="rounded border border-line p-2">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="gold">{p.kind.replaceAll("_", " ")}</Badge>
              <span>{p.title}</span>
              {p.project_name && <span className="text-xs text-mute">→ {p.project_name}</span>}
            </div>
            <p className="mt-1 text-xs text-mute">
              {p.rationale} ({p.members.length} items)
            </p>
            <div className="mt-1 flex gap-2">
              <Button small tone="gold" disabled={!operator || act.busy} onClick={() => void decide(p.id, "accept")}>
                Accept
              </Button>
              <Button small tone="ghost" disabled={!operator || act.busy} onClick={() => void decide(p.id, "dismiss")}>
                Dismiss
              </Button>
            </div>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function NewProject({ onMade }: { onMade: (id: string) => void }) {
  const { operator } = useOperator();
  const act = useAction();
  const [name, setName] = useState("");
  const [kind, setKind] = useState<(typeof KINDS)[number]>("project");
  const [folder, setFolder] = useState("");
  const [description, setDescription] = useState("");
  return (
    <form
      className="flex flex-wrap items-center gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        void act.run(async () => {
          const p = await send<ProjectDetail>("POST", "/projects", { actor: operator, name, kind, folder: folder || null, description });
          setName("");
          onMade(p.id);
        });
      }}
    >
      <input value={name} onChange={(e) => setName(e.target.value)} placeholder="New project name" maxLength={120} className={`${input} w-56`} aria-label="Project name" />
      <select value={kind} onChange={(e) => setKind(e.target.value as (typeof KINDS)[number])} className={input} aria-label="Kind">
        {KINDS.map((k) => (
          <option key={k}>{k}</option>
        ))}
      </select>
      <input value={folder} onChange={(e) => setFolder(e.target.value)} placeholder="Folder (optional)" maxLength={80} className={`${input} w-40`} />
      <input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Description (optional)" maxLength={2000} className={`${input} w-64`} />
      <Button type="submit" tone="gold" small disabled={!operator || act.busy || name.trim().length < 2}>
        Create
      </Button>
      <ErrorBox error={act.error} />
    </form>
  );
}

function Gallery({ open }: { open: (id: string) => void }) {
  const [q, setQ] = useState("");
  const params = useSearchParams();
  const kindParam = params.get("kind") ?? "";
  // Opened from a grouped notification: show only the projects it stands for.
  const batch = params.get("notification");
  const batchIds = useBatchIds(batch);
  const router = useRouter();
  const [kind, setKind] = useState(kindParam);
  useEffect(() => setKind(kindParam), [kindParam]);
  // New badges for the kinds on screen: collections, projects, or both for "All kinds".
  const unreadProjects = useUnread("projects");
  const unreadCollections = useUnread("collections");
  const unread = kind === "collection" ? unreadCollections : kind === "" ? new Set([...unreadProjects, ...unreadCollections]) : unreadProjects;
  const { summary } = useNotify();
  const [status, setStatus] = useState("active");
  // Reload when something new arrives, so new projects show up without a refresh.
  const list = useData(() => get<ProjectSummary[]>("/projects", { q, kind, status }), [q, kind, status, summary?.changed]);
  const folders = new Map<string, ProjectSummary[]>();
  const shown = batch && batchIds ? (list.data ?? []).filter((p) => batchIds.has(p.id)) : (list.data ?? []);
  for (const p of shown) folders.set(p.folder ?? "", [...(folders.get(p.folder ?? "") ?? []), p]);
  return (
    <div className="space-y-4">
      <Card title="New project">
        <NewProject onMade={open} />
        <p className="mt-2 text-xs text-mute">
          Or select artwork in the <Link href="/artwork" className="text-gold hover:underline">Artwork Library</Link> or ideas in the{" "}
          <Link href="/ideas" className="text-gold hover:underline">Idea Library</Link> and choose “Create project from selection”.
        </p>
      </Card>
      <div className="flex flex-wrap gap-2">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search projects" className={`${input} w-56`} />
        <select value={kind} onChange={(e) => setKind(e.target.value)} className={input}>
          <option value="">All kinds</option>
          {KINDS.map((k) => (
            <option key={k}>{k}</option>
          ))}
        </select>
        <select value={status} onChange={(e) => setStatus(e.target.value)} className={input}>
          <option value="active">Active</option>
          <option value="archived">Archived</option>
          <option value="all">All</option>
        </select>
      </div>
      {batch && <BatchBanner id={batch} onClear={() => router.push(kindParam ? `/projects?kind=${kindParam}` : "/projects")} />}
      <ErrorBox error={list.error} />
      {!list.data ? (
        <Loading />
      ) : shown.length === 0 ? (
        <Empty>{batch ? "None of these are in this list (they may be archived or removed)." : "No projects yet."}</Empty>
      ) : (
        [...folders.entries()]
          .sort(([a], [b]) => (a === "" ? 1 : b === "" ? -1 : a.localeCompare(b)))
          .map(([folder, ps]) => (
            <section key={folder}>
              <h2 className="mb-2 text-xs uppercase tracking-[0.14em] text-gold">{folder || "Not in a folder"}</h2>
              <div className="grid grid-cols-2 gap-3 md:grid-cols-3 2xl:grid-cols-5">
                {ps.map((p) => (
                  <ProjectTile key={p.id} p={p} isNew={unread.has(`project:${p.id}`)} />
                ))}
              </div>
            </section>
          ))
      )}
      <Proposals onAccepted={() => void list.reload()} />
    </div>
  );
}

function MemberCard({
  m,
  selected,
  toggle,
  projectId,
  onChange,
  dragging,
  isNew,
}: {
  isNew?: boolean;
  m: ProjectMember;
  selected: boolean;
  toggle: () => void;
  projectId: string;
  onChange: (d: ProjectDetail) => void;
  dragging: { from: string | null; set: (id: string | null) => void; drop: (to: string) => void };
}) {
  const { operator } = useOperator();
  const act = useAction();
  const [strength, setStrength] = useState(m.strength);
  useEffect(() => setStrength(m.strength), [m.strength]);
  const put = (body: Record<string, unknown>) =>
    act.run(async () => onChange(await send<ProjectDetail>("PUT", `/projects/${projectId}/members/${m.id}`, { actor: operator, ...body })));
  const href = m.kind === "artwork" ? `/artwork?id=${m.item_id}` : m.kind === "idea" ? `/ideas/view?id=${m.item_id}` : m.kind === "brand" ? `/brands?id=${m.item_id}` : null;
  return (
    <div
      draggable={m.state === "member"}
      onDragStart={() => dragging.set(m.id)}
      onDragOver={(e) => e.preventDefault()}
      onDrop={() => dragging.drop(m.id)}
      className={cx("overflow-hidden rounded-md border text-xs", selected ? "border-gold" : "border-line", dragging.from === m.id && "opacity-50", m.role === "excluded" && "opacity-60")}
      data-testid="project-member"
    >
      <button type="button" onClick={toggle} className="relative block w-full" aria-pressed={selected} aria-label={`Select ${m.title}`}>
        {m.kind === "note" ? (
          <div className="aspect-square w-full overflow-hidden bg-ink p-2 text-left text-[11px] text-text">“{m.note}”</div>
        ) : (
          <Thumb id={m.thumbnail_asset_id} alt={m.kind} />
        )}
        <span className={cx("absolute left-1 top-1 rounded border px-1 text-[10px]", selected ? "border-gold bg-gold text-ink" : "border-line bg-ink/80 text-mute")}>{selected ? "✓" : "select"}</span>
        <NewBadge show={isNew} className="absolute right-1 top-1" />
      </button>
      <div className="space-y-1 p-1.5">
        <div className="truncate" title={m.title}>
          {href ? (
            <Link href={href} className="hover:text-gold">
              {m.title}
            </Link>
          ) : (
            m.title
          )}
        </div>
        <div className="flex flex-wrap gap-1">
          <Badge>{m.kind}</Badge>
          {m.ip_basis && m.ip_basis !== "original" && <Badge tone="warn">{m.ip_basis.replaceAll("_", " ")}</Badge>}
          {m.other_projects > 0 && <span className="text-[10px] text-mute">also in {m.other_projects}</span>}
        </div>
        {m.state === "pending" ? (
          <div className="flex gap-1">
            <Button small tone="gold" disabled={!operator || act.busy} onClick={() => void put({ state: "member" })}>
              Accept
            </Button>
            <Button small tone="ghost" disabled={!operator || act.busy} onClick={() => void put({ state: "declined" })}>
              Decline
            </Button>
          </div>
        ) : (
          <>
            <select value={m.role} onChange={(e) => void put({ role: e.target.value })} className={`${input} w-full py-0.5 text-[11px]`} title={ROLE_HELP[m.role]} aria-label={`Role of ${m.title}`}>
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
            <label className="block text-[10px] text-mute" title="How strongly the reference is followed (in words to the image model)">
              strength {strength.toFixed(2)}
              <input type="range" min={0} max={1} step={0.05} value={strength} onChange={(e) => setStrength(Number(e.target.value))} onMouseUp={() => void put({ strength })} onTouchEnd={() => void put({ strength })} onKeyUp={() => void put({ strength })} className="w-full accent-[#c9a54a]" />
            </label>
          </>
        )}
        <ErrorBox error={act.error} />
      </div>
    </div>
  );
}

function AddItems({ projectId, onChange }: { projectId: string; onChange: (d: ProjectDetail) => void }) {
  const { operator } = useOperator();
  const act = useAction();
  const [tab, setTab] = useState<"artwork" | "ideas" | "note" | "upload">("artwork");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [note, setNote] = useState("");
  const art = useData(() => (tab === "artwork" ? get<ArtworkPage>("/artwork", { q: query, limit: 24 }) : Promise.resolve(null)), [tab, query]);
  const ideas = useData(() => (tab === "ideas" ? get<IdeaPage>("/ideas", { q: query, limit: 24 }) : Promise.resolve(null)), [tab, query]);
  const add = (kind: "artwork" | "idea", id: string) =>
    act.run(async () => onChange(await send<ProjectDetail>("POST", `/projects/${projectId}/members`, { actor: operator, items: [{ kind, id }] })));
  const upload = (file: File) =>
    act.run(async () => {
      const data = await new Promise<string>((resolve, reject) => {
        const r = new FileReader();
        r.onload = () => resolve(String(r.result));
        r.onerror = () => reject(new Error("could not read the file"));
        r.readAsDataURL(file);
      });
      onChange(await send<ProjectDetail>("POST", `/projects/${projectId}/uploads`, { actor: operator, filename: file.name, data_base64: data, description: file.name }));
    });
  return (
    <Card title="Add to this project">
      <div className="mb-2 flex flex-wrap gap-1">
        {(["artwork", "ideas", "note", "upload"] as const).map((t) => (
          <Button key={t} small tone={tab === t ? "gold" : "plain"} onClick={() => setTab(t)}>
            {t === "note" ? "Written direction" : t === "upload" ? "Upload a reference" : t === "ideas" ? "Ideas" : "Artwork"}
          </Button>
        ))}
      </div>
      <ErrorBox error={act.error} />
      {(tab === "artwork" || tab === "ideas") && (
        <>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              setQuery(q);
            }}
            className="mb-2 flex gap-2"
          >
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search" className={`${input} flex-1`} />
            <Button small type="submit">
              Search
            </Button>
          </form>
          <div className="grid max-h-72 grid-cols-3 gap-2 overflow-auto md:grid-cols-4">
            {tab === "artwork" &&
              art.data?.items.map((a) => (
                <button key={a.id} type="button" onClick={() => void add("artwork", a.id)} disabled={!operator || act.busy} className="rounded border border-line text-left text-[11px] hover:border-gold/60" title="Add">
                  <Thumb id={a.thumbnail_asset_id ?? a.master_asset_id} alt={a.title} />
                  <div className="truncate p-1">+ {a.title}</div>
                </button>
              ))}
            {tab === "ideas" &&
              ideas.data?.items.map((i) => (
                <button key={i.id} type="button" onClick={() => void add("idea", i.id)} disabled={!operator || act.busy} className="rounded border border-line p-1 text-left text-[11px] hover:border-gold/60">
                  + {i.title}
                </button>
              ))}
          </div>
        </>
      )}
      {tab === "note" && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void act.run(async () => {
              onChange(await send<ProjectDetail>("POST", `/projects/${projectId}/notes`, { actor: operator, text: note, role: "primary" }));
              setNote("");
            });
          }}
        >
          <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={3} maxLength={4000} placeholder="A creative direction in your own words, used as a reference" className={`${input} w-full`} />
          <Button small type="submit" disabled={!operator || act.busy || note.trim().length < 3}>
            Add direction
          </Button>
        </form>
      )}
      {tab === "upload" && (
        <div className="text-xs text-mute">
          <input type="file" accept="image/png,image/jpeg,image/webp" disabled={!operator || act.busy} onChange={(e) => e.target.files?.[0] && void upload(e.target.files[0])} aria-label="Upload reference image" />
          <p className="mt-1">PNG, JPEG or WebP up to 12 MB. Stored once in the asset store. Anything made from an uploaded reference is marked as needing a rights review.</p>
        </div>
      )}
    </Card>
  );
}

function Settings({ d, onChange }: { d: ProjectDetail; onChange: (d: ProjectDetail) => void }) {
  const { operator } = useOperator();
  const act = useAction();
  const [name, setName] = useState(d.name);
  const [description, setDescription] = useState(d.description);
  const [folder, setFolder] = useState(d.folder ?? "");
  const auto = d.autonomy as { enabled?: boolean; per_run?: number; weekly_limit?: number; outputs?: string[]; schedule?: string | null };
  const put = (body: Record<string, unknown>) => act.run(async () => onChange(await send<ProjectDetail>("PUT", `/projects/${d.id}`, { actor: operator, ...body })));
  return (
    <Card title="Project settings">
      <ErrorBox error={act.error} />
      <div className="grid gap-2 text-xs md:grid-cols-2">
        <input value={name} onChange={(e) => setName(e.target.value)} maxLength={120} className={input} aria-label="Name" />
        <input value={folder} onChange={(e) => setFolder(e.target.value)} maxLength={80} placeholder="Folder" className={input} aria-label="Folder" />
        <textarea value={description} onChange={(e) => setDescription(e.target.value)} rows={2} maxLength={2000} placeholder="Description" className={`${input} md:col-span-2`} />
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
        <Button small disabled={!operator || act.busy} onClick={() => void put({ name, description, folder: folder || null, clear_folder: !folder })}>
          Save
        </Button>
        <label className="text-mute">
          Generated work goes{" "}
          <select value={d.intake} onChange={(e) => void put({ intake: e.target.value })} className={input}>
            <option value="review">to this project&apos;s review queue</option>
            <option value="auto">straight into the project</option>
          </select>
        </label>
        <Button small tone="ghost" disabled={!operator || act.busy} onClick={() => void put({ status: d.status === "active" ? "archived" : "active" })}>
          {d.status === "active" ? "Archive" : "Restore"}
        </Button>
        <a href={`/api/projects/${d.id}/export`} className="text-gold hover:underline">
          Export (JSON)
        </a>
      </div>
      <div className="mt-3 rounded border border-line p-2 text-xs text-mute">
        <label className="flex items-center gap-1">
          <input
            type="checkbox"
            checked={Boolean(auto.enabled)}
            disabled={!operator || act.busy}
            onChange={(e) => void put({ autonomy: { enabled: e.target.checked, per_run: auto.per_run ?? 4, weekly_limit: auto.weekly_limit ?? 12, outputs: auto.outputs ?? ["artwork"], schedule: auto.schedule ?? null } })}
          />
          <span className="text-text">Autonomous expansion</span>: the factory may fill gaps in this project within its limits (at most {auto.per_run ?? 4} per run,{" "}
          {auto.weekly_limit ?? 12} a week), avoiding repeats. Runs happen when you start “Expand projects” or a scheduler calls <code>run-due</code>.
        </label>
        <JobForm submitLabel="Expand projects now" body={() => ({ kind: "expand_projects" })} disabled={!auto.enabled} note="Only projects with autonomy on." />
      </div>
    </Card>
  );
}

type ProjectTab = "overview" | "create" | "references" | "runs" | "settings";
const PROJECT_TABS: [ProjectTab, string][] = [
  ["overview", "Everything in this project"],
  ["create", "Create from this project"],
  ["references", "References (advanced)"],
  ["runs", "Runs"],
  ["settings", "Project settings and rules"],
];

/** An artwork in the project, with what you can do with it next. */
function ArtTile({ m, isNew, projectId }: { m: ProjectMember; isNew: boolean; projectId: string }) {
  return (
    <div className="overflow-hidden rounded-md border border-line text-xs" data-testid="project-artwork">
      <Link href={`/artwork?id=${m.item_id}`} className="relative block" title="Open the artwork">
        <Thumb id={m.thumbnail_asset_id} alt={m.title} />
        <NewBadge show={isNew} className="absolute right-1 top-1" />
      </Link>
      <div className="space-y-1 p-1.5">
        <div className="truncate" title={m.title}>
          {m.title}
        </div>
        <div className="flex flex-wrap gap-x-2 gap-y-0.5">
          <Link href={`/studio?artwork=${m.item_id}&step=edit&project=${projectId}`} className="text-gold hover:underline">
            Edit artwork
          </Link>
          <Link href={`/studio?artwork=${m.item_id}&step=place&project=${projectId}`} className="text-gold hover:underline">
            Place on product
          </Link>
        </div>
      </div>
    </div>
  );
}

const PRODUCT_NAME: Record<string, string> = { tee_back: "Tee", hat_front: "Hat", tumbler_wrap: "Tumbler" };

function Detail({ id }: { id: string }) {
  const { summary: live } = useNotify();
  const params = useSearchParams();
  const router = useRouter();
  const tab = (params.get("tab") as ProjectTab | null) ?? "overview";
  const setTab = (t: ProjectTab) => router.push(t === "overview" ? `/projects?id=${id}` : `/projects?id=${id}&tab=${t}`);
  const proj = useData(() => get<ProjectDetail>(`/projects/${id}`), [id, live?.projects[id]]);
  const caps = useData(() => get<Capabilities>("/generation/capabilities"), []);
  const { operator } = useOperator();
  const act = useAction();
  const [selected, setSelected] = useState<string[]>([]);
  const [from, setFrom] = useState<string | null>(null);
  const [action, setAction] = useState<string | null>(null);
  // Opening a project marks the project itself read; its new items stay new until opened.
  useMarkOpened("project", id);
  const fresh = useUnread("projects", { project: id });
  const freshCount = fresh.size;
  const d = proj.data;
  if (!d || d.id !== id) return proj.error ? <ErrorBox error={proj.error} /> : <Loading />;
  const members = d.members.filter((m) => m.state === "member");
  const pending = d.members.filter((m) => m.state === "pending");
  const art = members.filter((m) => m.kind === "artwork" && m.item_id);
  const ideas = members.filter((m) => m.kind === "idea" && m.item_id);
  const others = members.filter((m) => !(m.kind === "artwork" && m.item_id) && !(m.kind === "idea" && m.item_id));
  const toggle = (mid: string) => setSelected((s) => (s.includes(mid) ? s.filter((x) => x !== mid) : [...s, mid]));
  const drop = (to: string) => {
    if (!from || from === to) return setFrom(null);
    const ids = members.map((m) => m.id);
    const fi = ids.indexOf(from);
    ids.splice(fi, 1);
    ids.splice(ids.indexOf(to), 0, from);
    setFrom(null);
    void act.run(async () => proj.setData(await send<ProjectDetail>("POST", `/projects/${id}/order`, { actor: operator, member_ids: ids })));
  };
  const removeSelected = () =>
    act.run(async () => {
      let last: ProjectDetail | null = null;
      for (const mid of selected) last = await send<ProjectDetail>("POST", `/projects/${id}/members/${mid}/remove`, { actor: operator });
      if (last) proj.setData(last);
      setSelected([]);
    });
  const actions = Object.entries(caps.data?.actions ?? {});
  const picked = members.filter((m) => selected.includes(m.id) && m.item_id).map((m) => ({ type: m.kind, id: m.item_id as string }));
  const layouts = d.layouts ?? [];
  return (
    <div>
      <PageHeader
        title={d.name}
        intro={d.description || (d.kind === "collection" ? "A collection: its artwork, ideas and product layouts in one place." : "A project: its artwork, ideas, collections and product layouts in one place.")}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {freshCount > 0 && <span className="text-sm text-gold">{freshCount} new for you</span>}
            <ReadButtons items={picked} section="projects" filter={{ project_id: id }} />
            <FollowButton type="project" id={id} label={d.name} />
            <Link href="/projects" className="text-sm text-gold hover:underline">
              All projects
            </Link>
          </div>
        }
      />
      <ErrorBox error={act.error} />
      {d.generation_failed && (
        <div className="mb-4 rounded-md border border-bad/50 bg-bad/10 px-3 py-2 text-sm text-bad" data-testid="generation-failed">
          {d.generation_failed}
        </div>
      )}
      <div className="mb-4 flex flex-wrap gap-1" role="tablist" aria-label="Project">
        {PROJECT_TABS.map(([k, name]) => (
          <button
            key={k}
            type="button"
            role="tab"
            aria-selected={tab === k}
            onClick={() => setTab(k)}
            className={cx("rounded-md border px-3 py-1.5 text-sm", tab === k ? "border-gold bg-gold/10 text-gold-hi" : "border-line text-mute hover:text-gold")}
          >
            {name}
            {k === "overview" && pending.length > 0 ? ` (${pending.length} to review)` : ""}
          </button>
        ))}
      </div>

      {tab === "overview" && (
        <div className="grid gap-4 xl:grid-cols-[1fr_420px]">
          <div className="space-y-4">
            {pending.length > 0 && (
              <Card title={`Waiting for your decision (${pending.length})`}>
                <p className="mb-2 text-xs text-mute">Made for this project. Accept to add it; declined items stay in the Library.</p>
                <div className="grid grid-cols-3 gap-2 md:grid-cols-5">
                  {pending.map((m) => (
                    <MemberCard key={m.id} m={m} isNew={fresh.has(`${m.kind}:${m.item_id}`)} selected={false} toggle={() => {}} projectId={id} onChange={proj.setData} dragging={{ from, set: setFrom, drop }} />
                  ))}
                </div>
              </Card>
            )}
            <ProjectDirectionCard projectId={id} />
            <Card title="Project DNA">
              <GroupDnaCard projectId={id} name={d.name} />
            </Card>
            <Card title={`Artwork (${art.length})`} right={<Button small tone="gold" onClick={() => setTab("create")}>Make more artwork</Button>}>
              {art.length === 0 ? (
                <Empty>No artwork yet. Add some on the right, or make new artwork from this project.</Empty>
              ) : (
                <div className="grid grid-cols-2 gap-2 md:grid-cols-4 2xl:grid-cols-5" data-testid="project-artwork-grid">
                  {art.map((m) => (
                    <ArtTile key={m.id} m={m} isNew={fresh.has(`${m.kind}:${m.item_id}`)} projectId={id} />
                  ))}
                </div>
              )}
            </Card>
            <Card title={`Saved product layouts (${layouts.length})`}>
              {layouts.length === 0 ? (
                <Empty>No product layouts yet. Choose “Place on product” on an artwork above.</Empty>
              ) : (
                <div className="grid grid-cols-2 gap-2 md:grid-cols-4 2xl:grid-cols-5" data-testid="project-layouts">
                  {layouts.map((l) => (
                    <Link key={l.id} href={`/studio?design=${l.design_id}&layout=${l.id}&project=${id}`} className="overflow-hidden rounded-md border border-line text-xs hover:border-gold/60" data-testid="project-layout">
                      <Thumb id={l.mockup_asset_id} alt={l.name} />
                      <div className="p-1.5">
                        <div className="truncate">{l.name}</div>
                        <div className="truncate text-mute">
                          {PRODUCT_NAME[l.product] ?? l.product} · {l.design_title} · {when(l.updated_at)}
                        </div>
                        <div className="text-gold">Open layout</div>
                      </div>
                    </Link>
                  ))}
                </div>
              )}
            </Card>
            <Card title={`Ideas (${ideas.length})`}>
              {ideas.length === 0 ? (
                <Empty>No ideas in this project yet.</Empty>
              ) : (
                <ul className="divide-y divide-line/50 text-sm" data-testid="project-ideas">
                  {ideas.map((m) => (
                    <li key={m.id} className="flex items-center gap-2 py-1.5">
                      <NewBadge show={fresh.has(`idea:${m.item_id}`)} />
                      <Link href={`/ideas/view?id=${m.item_id}`} className="hover:text-gold">
                        {m.title}
                      </Link>
                      {m.detail && <span className="truncate text-xs text-mute">{m.detail}</span>}
                    </li>
                  ))}
                </ul>
              )}
            </Card>
            <Card title={`Collections (${d.children.length})`}>
              {d.children.length === 0 ? (
                <Empty>No collections in this project yet. Use “Create from this project” and choose a collection.</Empty>
              ) : (
                <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
                  {d.children.map((p) => (
                    <ProjectTile key={p.id} p={p} isNew={false} />
                  ))}
                </div>
              )}
            </Card>
            {others.length > 0 && (
              <Card title={`Other references (${others.length})`}>
                <div className="grid grid-cols-3 gap-2 md:grid-cols-5">
                  {others.map((m) => (
                    <div key={m.id} className="overflow-hidden rounded-md border border-line text-[11px]">
                      {m.kind === "note" ? <div className="aspect-square overflow-hidden bg-ink p-2">“{m.note}”</div> : <Thumb id={m.thumbnail_asset_id} alt={m.kind} />}
                      <div className="truncate p-1">{m.title}</div>
                    </div>
                  ))}
                </div>
              </Card>
            )}
            {d.related_projects.length > 0 && (
              <Card title="Related projects">
                <ul className="space-y-1 text-sm">
                  {d.related_projects.map((p) => (
                    <li key={p.id}>
                      <Link href={`/projects?id=${p.id}`} className="text-gold hover:underline">
                        {p.name}
                      </Link>{" "}
                      <span className="text-xs text-mute">shares items</span>
                    </li>
                  ))}
                </ul>
              </Card>
            )}
          </div>
          <div className="space-y-4">
            <AddItems projectId={id} onChange={proj.setData} />
          </div>
        </div>
      )}

      {tab === "create" && (
        <Card title="Create from this project">
          <div className="mb-2 flex flex-wrap gap-1">
            <Button small tone={action === null ? "gold" : "plain"} onClick={() => setAction(null)}>
              Custom
            </Button>
            {actions.map(([k, label]) => (
              <Button key={k} small tone={action === k ? "gold" : "plain"} onClick={() => setAction(k)}>
                {label}
              </Button>
            ))}
          </div>
          <GenerationControl
            key={`${action}-${selected.join(",")}`}
            initial={{ project_id: id, exploration: "project", reference_member_ids: selected, output_types: ["artwork"], quantity: 4 }}
            action={action}
            compact
            context={
              <p className="text-xs text-mute">
                {selected.length ? `Using the ${selected.length} selected item(s) as references.` : "Using the whole project as references."} Choose items and their roles under
                References (advanced).
              </p>
            }
            onStarted={() => void proj.reload()}
          />
        </Card>
      )}

      {tab === "references" && (
        <div className="grid gap-4 xl:grid-cols-[1fr_420px]">
          <Card
            title={`References (${members.length})`}
            right={
              <div className="flex flex-wrap gap-2 text-xs">
                <span className="text-mute">{selected.length} selected</span>
                <Button small tone="ghost" onClick={() => setSelected(selected.length ? [] : members.map((m) => m.id))}>
                  {selected.length ? "Clear selection" : "Select all"}
                </Button>
                <Button small tone="ghost" disabled={!selected.length || !operator || act.busy} onClick={() => void removeSelected()}>
                  Remove from project
                </Button>
              </div>
            }
          >
            <p className="mb-2 text-xs text-mute">
              How each item is used when the project generates something: its role and how strongly it is followed. Select items to use only those.
            </p>
            {members.length === 0 ? (
              <Empty>Nothing in this project yet. Add artwork, ideas, a written direction or an uploaded reference.</Empty>
            ) : (
              <div className="grid grid-cols-2 gap-2 md:grid-cols-4 2xl:grid-cols-5" data-testid="project-members">
                {members.map((m) => (
                  <MemberCard key={m.id} m={m} isNew={fresh.has(`${m.kind}:${m.item_id}`)} selected={selected.includes(m.id)} toggle={() => toggle(m.id)} projectId={id} onChange={proj.setData} dragging={{ from, set: setFrom, drop }} />
                ))}
              </div>
            )}
            <p className="mt-2 text-[11px] text-mute">Drag to reorder. Removing takes an item out of this project only; the artwork or idea and its file are untouched.</p>
          </Card>
          <ProfileCard kind="project" id={id} profile={d.profile} versions={d.profile_versions} memberIds={selected} onChanged={() => void proj.reload()} />
        </div>
      )}

      {tab === "runs" && (
        <Card title="Runs from this project">
          <RunList runs={d.runs} />
        </Card>
      )}

      {tab === "settings" && (
        <div className="grid gap-4 lg:grid-cols-2">
          <Settings d={d} onChange={proj.setData} />
          <Card title="Project exclusions and inclusions">
            <RuleEditor scope="project" scopeRef={id} />
          </Card>
          <Card title="Project equipment">
            <EquipmentRestrictions scope="project" scopeRef={id} />
          </Card>
        </div>
      )}
    </div>
  );
}

function Projects() {
  const id = useSearchParams().get("id");
  const router = useRouter();
  // Opening a project (also a newly created one) goes through the URL, so "All projects"
  // and the browser's back button return to the gallery.
  if (id) return <Detail key={id} id={id} />;
  return (
    <div>
      <PageHeader
        title="Projects"
        intro="Group artwork, ideas, collections and product layouts around one piece of work. Open a project to see everything in it and continue where you left off."
        actions={
          <Link href="/create" className="text-sm text-gold hover:underline">
            Create something
          </Link>
        }
      />
      <Gallery open={(pid) => router.push(`/projects?id=${pid}`)} />
    </div>
  );
}

export default function ProjectsPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Projects />
    </Suspense>
  );
}

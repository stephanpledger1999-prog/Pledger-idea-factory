"use client";

import Link from "next/link";
import { assetUrl, get, type ProjectSummary, type Recent, type Status } from "@/lib/api";
import { useData } from "@/lib/hooks";
import { Card, Empty, ErrorBox, Loading, PageHeader, cx, when } from "@/components/ui";

const KIND_LABEL: Record<string, string> = {
  design: "Editing",
  layout: "Product layout",
  project: "Project",
  artwork: "Artwork",
  run: "Run",
};

function Action({ href, title, body, testid }: { href: string; title: string; body: string; testid: string }) {
  return (
    <Link
      href={href}
      data-testid={testid}
      className="group block rounded-lg border border-line bg-panel p-5 transition hover:border-gold/70 hover:bg-coal"
    >
      <div className="text-lg font-semibold text-gold-hi group-hover:text-gold">{title}</div>
      <p className="mt-1 text-sm text-mute">{body}</p>
    </Link>
  );
}

function Thumb({ id, label }: { id: string | null | undefined; label: string }) {
  return id ? (
    <img src={assetUrl(id)} alt="" loading="lazy" className="art-surface h-14 w-14 shrink-0 rounded object-cover" />
  ) : (
    <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded bg-ink text-[10px] text-mute">{label}</div>
  );
}

/** Home: the three things people come to do, and the work they were last on. */
export default function Home() {
  const recent = useData(() => get<Recent>("/recent", { limit: 12 }), [], 15000);
  const projects = useData(() => get<ProjectSummary[]>("/projects", { status: "active" }), []);
  const status = useData(() => get<Status>("/status"), [], 30000);
  const r = recent.data;
  const latestProjects = (projects.data ?? []).slice(0, 4);
  const s = status.data;
  return (
    <div>
      <PageHeader title="Home" intro="Start something new, or pick up where you left off." />

      <div className="grid gap-4 md:grid-cols-3">
        <Action href="/create?make=artwork" testid="home-make-artwork" title="Make artwork" body="Describe a design in your own words and get original artwork you can edit and put on products." />
        <Action href="/create?make=product&pictures=0" testid="home-generate-ideas" title="Generate ideas" body="Get product ideas, collections or business ideas. You choose which on the next screen." />
        <div className="rounded-lg border border-line bg-panel p-5" data-testid="home-continue-project">
          <div className="text-lg font-semibold text-gold-hi">Continue a project</div>
          {projects.data && latestProjects.length === 0 ? (
            <p className="mt-1 text-sm text-mute">
              No projects yet.{" "}
              <Link href="/projects" className="text-gold hover:underline">
                Start one
              </Link>
              .
            </p>
          ) : (
            <ul className="mt-2 space-y-1 text-sm">
              {latestProjects.map((p) => (
                <li key={p.id} className="flex items-center gap-2">
                  {p.preview_asset_ids[0] ? (
                    <img src={assetUrl(p.preview_asset_ids[0])} alt="" className="art-surface h-7 w-7 rounded object-cover" />
                  ) : (
                    <span className="h-7 w-7 rounded bg-ink" />
                  )}
                  <Link href={`/projects?id=${p.id}`} className="truncate hover:text-gold">
                    {p.name}
                  </Link>
                  <span className="ml-auto shrink-0 text-[11px] text-mute">{when(p.updated_at)}</span>
                </li>
              ))}
            </ul>
          )}
          <Link href="/projects" className="mt-2 inline-block text-xs text-gold hover:underline">
            All projects
          </Link>
        </div>
      </div>

      {(r?.running || (s && s.review_waiting > 0) || (s && s.mode !== "running")) && (
        <div className="mt-4 space-y-2" data-testid="home-now">
          {r?.running && (
            <p className="rounded-md border border-gold/40 bg-gold/5 px-3 py-2 text-sm text-gold">
              Working on it: the current {r.running.what}, started by {r.running.actor} {when(r.running.started_at)}. Anything else you start waits for it and then
              starts by itself.
            </p>
          )}
          {s && s.review_waiting > 0 && (
            <p className="rounded-md border border-line px-3 py-2 text-sm">
              {s.review_waiting} idea{s.review_waiting === 1 ? " is" : "s are"} waiting for your decision.{" "}
              <Link href="/review" className="text-gold hover:underline">
                Review them
              </Link>
            </p>
          )}
        </div>
      )}

      <Card title="Pick up where you left off" className="mt-6">
        <ErrorBox error={recent.error} />
        {!r ? (
          <Loading />
        ) : r.items.length === 0 ? (
          <Empty>Nothing yet. Start with “Make artwork” above.</Empty>
        ) : (
          <ul className="grid gap-2 md:grid-cols-2 xl:grid-cols-3" data-testid="recent-work">
            {r.items.map((i) => (
              <li key={`${i.kind}-${i.id}`}>
                <Link href={i.href} className="flex items-center gap-3 rounded-md border border-line p-2 transition hover:border-gold/60" data-testid="recent-item">
                  <Thumb id={i.thumbnail_asset_id} label={KIND_LABEL[i.kind] ?? i.kind} />
                  <span className="min-w-0">
                    <span className="block truncate text-sm">{i.title}</span>
                    <span className={cx("block truncate text-xs", i.detail.startsWith("Waiting") ? "text-gold" : "text-mute")}>{i.detail}</span>
                    <span className="block text-[11px] text-mute">
                      {KIND_LABEL[i.kind] ?? i.kind} · {when(i.at)}
                    </span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

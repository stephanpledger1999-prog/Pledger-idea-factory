"use client";

import Link from "next/link";
import { useState } from "react";
import { get, send, type ProjectDetail, type ProjectSummary } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Button, ErrorBox, input } from "@/components/ui";

/** Put one artwork or idea into a project (or a new one), from wherever it is shown. */
export function AddToProject({ kind, id, title }: { kind: "artwork" | "idea"; id: string; title: string }) {
  const { operator } = useOperator();
  const [open, setOpen] = useState(false);
  const [pick, setPick] = useState("");
  const [name, setName] = useState("");
  const [added, setAdded] = useState<{ id: string; name: string } | null>(null);
  const projects = useData(() => (open ? get<ProjectSummary[]>("/projects", { status: "active" }) : Promise.resolve(null)), [open]);
  const act = useAction();
  const add = () =>
    act.run(async () => {
      if (pick === "new") {
        const p = await send<ProjectDetail>("POST", "/projects", { actor: operator, name: name.trim(), kind: "project", items: [{ kind, id }] });
        setAdded({ id: p.id, name: p.name });
      } else {
        const p = await send<ProjectDetail>("POST", `/projects/${pick}/members`, { actor: operator, items: [{ kind, id }] });
        setAdded({ id: p.id, name: p.name });
      }
      setOpen(false);
    });
  if (!open)
    return (
      <span className="inline-flex flex-wrap items-center gap-2">
        <Button small onClick={() => setOpen(true)} disabled={!operator}>
          Add to project
        </Button>
        {added && (
          <span className="text-xs text-ok" data-testid="added-to-project">
            Added to{" "}
            <Link href={`/projects?id=${added.id}`} className="underline">
              {added.name}
            </Link>
          </span>
        )}
      </span>
    );
  return (
    <div className="mt-2 w-full rounded-md border border-line p-2 text-sm" data-testid="add-to-project">
      <label className="block text-xs text-mute">
        Add “{title}” to
        <select value={pick} onChange={(e) => setPick(e.target.value)} className={`${input} mt-1 w-full`} aria-label="Project to add to">
          <option value="">Choose a project…</option>
          {projects.data?.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
              {p.kind === "collection" ? " (collection)" : ""}
            </option>
          ))}
          <option value="new">A new project…</option>
        </select>
      </label>
      {pick === "new" && (
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="New project name" maxLength={120} className={`${input} mt-2 w-full`} aria-label="New project name" />
      )}
      <ErrorBox error={act.error ?? projects.error} />
      <div className="mt-2 flex gap-2">
        <Button small tone="gold" disabled={!operator || act.busy || !pick || (pick === "new" && name.trim().length < 2)} onClick={() => void add()}>
          Add
        </Button>
        <Button small tone="ghost" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
    </div>
  );
}

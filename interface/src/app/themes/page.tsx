"use client";

import Link from "next/link";
import { useState } from "react";
import { get, send, type Themes } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Badge, Button, Card, ErrorBox, Loading, NotBuilt, PageHeader, ReasonForm, input, when } from "@/components/ui";
import { FollowButton, NewBadge, ReadButtons } from "@/components/Notify";
import { useNotify, useUnread } from "@/lib/notify";

export default function Categories() {
  const { summary } = useNotify();
  // Reload when categories are discovered, so new ones appear without a refresh.
  const t = useData(() => get<Themes>("/themes"), [summary?.counters.themes]);
  const { operator } = useOperator();
  const act = useAction();
  const [editing, setEditing] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [reason, setReason] = useState("");
  const unread = useUnread("themes");

  const d = t.data;
  if (!d) return t.error ? <ErrorBox error={t.error} /> : <Loading />;
  const max = Math.max(1, ...d.themes.map((x) => x.ideas));

  return (
    <div>
      <PageHeader
        title="Categories"
        intro="Categories the factory created and curates itself as ideas arrive. Every rename or merge is recorded and can be undone. An idea can sit in more than one category."
      />
      <ErrorBox error={act.error} />
      <div className="grid gap-4 xl:grid-cols-3">
        <div className="xl:col-span-2">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-xs text-mute">
            <span>
              {d.themes.length} active categories · {d.unsorted} ideas not yet sorted
            </span>
            <ReadButtons items={[]} section="themes" />
          </div>
          <div className="grid gap-3 md:grid-cols-2">
            {d.themes.map((th) => (
              <Card key={th.id}>
                <div className="flex items-start justify-between gap-2">
                  <span className="flex flex-wrap items-center gap-1.5">
                    <NewBadge show={unread.has(`theme:${th.id}`)} />
                    <Link href={`/ideas?theme=${th.id}`} className="font-medium hover:text-gold">
                      {th.name}
                    </Link>
                    {(summary?.themes[th.id] ?? 0) > 0 && <span className="text-[11px] text-gold">{summary?.themes[th.id]} new ideas</span>}
                  </span>
                  <span className="text-lg font-semibold text-gold">{th.ideas}</span>
                </div>
                <div className="mt-2 h-1 rounded bg-coal">
                  <div className="h-1 rounded bg-gold/70" style={{ width: `${(th.ideas / max) * 100}%` }} />
                </div>
                {th.description && <p className="mt-2 text-sm text-mute">{th.description}</p>}
                {th.aliases.length > 0 && <p className="mt-2 text-[11px] text-mute">Also known as: {th.aliases.join(", ")}</p>}
                {editing === th.id ? (
                  <form
                    className="mt-3 space-y-2"
                    onSubmit={(e) => {
                      e.preventDefault();
                      void act.run(async () => {
                        t.setData(await send<Themes>("POST", `/themes/${th.id}/rename`, { actor: operator, name, reason }));
                        setEditing(null);
                      });
                    }}
                  >
                    <input value={name} onChange={(e) => setName(e.target.value)} className={`${input} w-full`} />
                    <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Why?" className={`${input} w-full`} />
                    <div className="flex gap-2">
                      <Button small type="submit" tone="gold" disabled={!name.trim() || !reason.trim() || act.busy}>
                        Rename
                      </Button>
                      <Button small tone="ghost" onClick={() => setEditing(null)}>
                        Cancel
                      </Button>
                    </div>
                  </form>
                ) : (
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    <FollowButton type="theme" id={th.id} label={th.name} />
                    <Button
                      small
                      tone="ghost"
                      disabled={!operator}
                      onClick={() => {
                        setEditing(th.id);
                        setName(th.name);
                        setReason("");
                      }}
                    >
                      Rename
                    </Button>
                  </div>
                )}
              </Card>
            ))}
          </div>
          <div className="mt-4">
            <NotBuilt what="knowledge graph view, sub-categories and automatic restructuring" when="Phase 5, advanced knowledge" />
          </div>
        </div>

        <Card title="Change history">
          <ul className="space-y-3 text-sm">
            {d.changes.map((c) => (
              <li key={c.id} className="border-b border-line/50 pb-2 last:border-0">
                <div className="flex items-center gap-2">
                  <Badge tone={c.kind === "undo" ? "warn" : "plain"}>{c.kind}</Badge>
                  <span className="truncate">
                    {c.kind === "rename" || c.kind === "merge" ? `${c.name_before} → ${c.name_after}` : c.name_after ?? c.name_before}
                  </span>
                </div>
                <div className="mt-1 text-xs text-mute">
                  {c.actor}: {c.reason} ({when(c.created_at)}){c.undone && " · undone"}
                </div>
                {c.undoable && (
                  <div className="mt-1">
                    <ReasonForm
                      small
                      label="Undo"
                      placeholder="Why undo?"
                      busy={act.busy || !operator}
                      onSubmit={(r) =>
                        act.run(async () => t.setData(await send<Themes>("POST", `/themes/changes/${c.id}/undo`, { actor: operator, reason: r })))
                      }
                    />
                  </div>
                )}
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </div>
  );
}

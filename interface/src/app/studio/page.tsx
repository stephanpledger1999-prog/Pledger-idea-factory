"use client";

import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { BatchBanner, NewBadge, ReadButtons } from "@/components/Notify";
import { useBatchIds, useMarkOpened, useNotify, useUnread } from "@/lib/notify";
import { assetUrl, get, send, type AssetDetail, type AssetSummary } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Badge, Button, Card, Empty, ErrorBox, Loading, NotBuilt, PageHeader, cx, fullTime, input, when } from "@/components/ui";
import { JobForm } from "@/components/Jobs";

const STATUSES = ["draft", "shortlisted", "approved", "rejected"] as const;

function statusTone(s: string) {
  return s === "approved" ? "ok" : s === "rejected" ? "bad" : s === "shortlisted" ? "gold" : "plain";
}

function Detail({ id, onChanged }: { id: string; onChanged: () => void }) {
  const a = useData(() => get<AssetDetail>(`/assets/${id}`), [id]);
  const { operator } = useOperator();
  const act = useAction();
  const [note, setNote] = useState("");
  const [instruction, setInstruction] = useState("");
  useMarkOpened("asset", a.data?.id === id ? id : null);
  const d = a.data;
  // Never show or act on a previously selected asset while the new one loads.
  if (!d || d.id !== id) return a.error ? <ErrorBox error={a.error} /> : <Loading />;
  const mark = (status: string) =>
    act.run(async () => {
      a.setData(await send<AssetDetail>("POST", `/assets/${id}/status`, { actor: operator, status, note }));
      setNote("");
      onChanged();
    });
  return (
    <Card>
      <img src={assetUrl(d.id)} alt={d.brief} className="w-full rounded-md" />
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Badge tone={statusTone(d.status)}>{d.status}</Badge>
        <Badge>{d.kind}</Badge>
        <span className="text-xs text-mute">
          {d.width}×{d.height} · {d.provider} {d.model ?? ""} · {fullTime(d.created_at)}
        </span>
      </div>
      {d.idea_id && (
        <Link href={`/ideas/view?id=${d.idea_id}`} className="mt-2 block text-sm text-gold hover:underline">
          {d.idea_title}
        </Link>
      )}
      <ErrorBox error={act.error} />
      <textarea value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} rows={2} placeholder="Note (optional)" className={`${input} mt-3 w-full`} />
      <div className="mt-2 flex flex-wrap gap-2">
        {STATUSES.filter((s) => s !== d.status).map((s) => (
          <Button key={s} small tone={s === "approved" ? "gold" : s === "rejected" ? "danger" : "plain"} disabled={!operator || act.busy} onClick={() => mark(s)}>
            {s === "draft" ? "Back to draft" : s === "shortlisted" ? "Shortlist" : s === "approved" ? "Approve" : "Reject"}
          </Button>
        ))}
      </div>
      <div className="mt-4 text-[11px] uppercase tracking-[0.14em] text-gold">Edit this image</div>
      <div className="mt-2">
        <JobForm
          submitLabel="Make an edited copy"
          disabled={instruction.trim().length < 3}
          body={() => ({ kind: "edit_asset", asset_id: d.id, instruction: instruction.trim() })}
          onFinished={(job) => {
            if (job.state === "finished") setInstruction("");
            onChanged();
          }}
          note="The original stays; the edit is saved as a new image linked to it."
        >
          <textarea
            value={instruction}
            onChange={(e) => setInstruction(e.target.value)}
            maxLength={1000}
            rows={2}
            placeholder="What to change, e.g. make the background charcoal and the lettering metallic gold"
            className={`${input} w-full`}
          />
        </JobForm>
      </div>
      <details className="mt-3 text-xs text-mute">
        <summary className="cursor-pointer hover:text-gold">Brief, prompt and terms</summary>
        <p className="mt-2 whitespace-pre-line">
          <strong className="text-text">Brief:</strong> {d.brief}
        </p>
        <p className="mt-2 whitespace-pre-line">
          <strong className="text-text">Prompt ({d.prompt_version}):</strong> {d.prompt}
        </p>
        <p className="mt-2">
          <strong className="text-text">Terms:</strong> {d.license_terms}
        </p>
        {d.parent_id && (
          <p className="mt-2">
            Edited from <Link href={`/studio?asset=${d.parent_id}`} className="text-gold">another image</Link>
          </p>
        )}
      </details>
      {d.notes.length > 0 && (
        <ul className="mt-3 space-y-1 border-t border-line/50 pt-2 text-xs text-mute">
          {d.notes.map((n, i) => (
            <li key={i}>
              <span className="text-text">{n.actor}</span>: {n.note} ({when(n.created_at)})
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function Studio() {
  const params = useSearchParams();
  const param = params.get("asset");
  const batch = params.get("notification");
  const router = useRouter();
  const batchIds = useBatchIds(batch);
  const unread = useUnread("studio");
  const { summary } = useNotify();
  const [filter, setFilter] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  useEffect(() => {
    if (param) setSelected(param);
  }, [param]);
  const list = useData(() => get<AssetSummary[]>("/assets", { status: filter }), [filter, summary?.counters.studio]);

  return (
    <div>
      <PageHeader
        title="Creative Studio"
        intro="Visual concepts and mockups made for ideas. Shortlist, approve or reject them; every decision is kept with the image."
        actions={
          <>
          <Link href="/generate" className="self-center text-sm text-gold hover:underline">
            Generation Control Center
          </Link>
          <select value={filter} onChange={(e) => setFilter(e.target.value)} className={input}>
            <option value="">All visuals</option>
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
          </>
        }
      />
      <div className="mb-4">
        <NotBuilt
          what="side-by-side comparison, brand style boards, vector and typography tools"
          when="later in Phase 3. Edits run from here; new visuals start on the Command Center"
        />
      </div>
      <ErrorBox error={list.error} />
      {batch && <BatchBanner id={batch} onClear={() => router.push("/studio")} />}
      <div className="mb-2 flex justify-end">
        <ReadButtons items={[]} section="studio" />
      </div>
      <div className="grid gap-4 xl:grid-cols-[1fr_420px]">
        <div>
          {list.data && list.data.length === 0 ? (
            <Empty>No visuals yet. Start “Make visuals” on the Command Center.</Empty>
          ) : (
            <div className="grid grid-cols-2 gap-3 md:grid-cols-3 2xl:grid-cols-4">
              {list.data?.filter((a) => !batchIds || batchIds.has(a.id)).map((a) => (
                <button
                  key={a.id}
                  onClick={() => setSelected(a.id)}
                  className={cx(
                    "relative overflow-hidden rounded-md border text-left transition",
                    selected === a.id ? "border-gold" : "border-line hover:border-gold/60",
                  )}
                >
                  <NewBadge show={unread.has(`asset:${a.id}`)} className="absolute right-1 top-1" />
                  <img src={assetUrl(a.id)} alt={a.brief} loading="lazy" className="aspect-square w-full object-cover" />
                  <div className="p-2">
                    <div className="truncate text-xs">{a.idea_title ?? a.kind}</div>
                    <Badge tone={statusTone(a.status)}>{a.status}</Badge>
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>
        <div>{selected ? <Detail key={selected} id={selected} onChanged={() => void list.reload()} /> : <Empty>Select a visual.</Empty>}</div>
      </div>
    </div>
  );
}

export default function StudioPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Studio />
    </Suspense>
  );
}

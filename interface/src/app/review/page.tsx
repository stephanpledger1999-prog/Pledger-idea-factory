"use client";

import Link from "next/link";
import { useState } from "react";
import { assetUrl, get, send, type ReviewItem, type ReviewQueue } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Badge, Button, Card, Empty, ErrorBox, LANE_LABEL, Loading, PageHeader, input, laneTone, when } from "@/components/ui";

function Decide({ item, onDone }: { item: ReviewItem; onDone: (q: ReviewQueue) => void }) {
  const { operator } = useOperator();
  const act = useAction();
  const [note, setNote] = useState("");
  const decide = (decision: "approve" | "decline" | "return") =>
    act.run(async () => onDone(await send<ReviewQueue>("POST", `/ideas/${item.id}/decision`, { actor: operator, decision, note })));
  return (
    <div className="mt-3 border-t border-line/60 pt-3">
      <textarea
        value={note}
        onChange={(e) => setNote(e.target.value)}
        maxLength={2000}
        rows={2}
        placeholder="Your reasoning (needed to decline or send back; helps the factory learn)"
        className={`${input} w-full`}
      />
      <ErrorBox error={act.error} />
      <div className="mt-2 flex flex-wrap gap-2">
        <Button tone="gold" disabled={!operator || act.busy} onClick={() => decide("approve")}>
          Approve
        </Button>
        <Button disabled={!operator || act.busy || !note.trim()} onClick={() => decide("return")}>
          Send back
        </Button>
        <Button tone="danger" disabled={!operator || act.busy || !note.trim()} onClick={() => decide("decline")}>
          Decline
        </Button>
      </div>
    </div>
  );
}

export default function Review() {
  const q = useData(() => get<ReviewQueue>("/review"), [], 15000);
  const d = q.data;
  if (!d) return q.error ? <ErrorBox error={q.error} /> : <Loading />;
  return (
    <div>
      <PageHeader
        title="Review Queue"
        intro={
          <>
            Ideas you or the factory chose for a closer look. Approving records your judgement; it is not a production
            authorization and not proof that customers want it. Declined ideas are archived with your reason, never deleted.
          </>
        }
      />
      <div className="mb-5 flex flex-wrap gap-4 text-sm">
        <Badge tone={d.added_7d >= d.capacity_per_week ? "warn" : "gold"}>
          {d.added_7d} of {d.capacity_per_week} review slots used in the last 7 days
        </Badge>
        <span className="text-xs text-mute">Change the weekly capacity in Settings. It never limits how many ideas the factory discovers.</span>
      </div>

      <h2 className="mb-3 text-xs font-semibold uppercase tracking-[0.14em] text-gold">Waiting ({d.waiting.length})</h2>
      {d.waiting.length === 0 ? (
        <Empty>
          Nothing waiting. Open an idea in the <Link href="/ideas" className="text-gold hover:underline">Idea Library</Link> and choose
          “Send to review”.
        </Empty>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {d.waiting.map((i) => (
            <Card key={i.id}>
              <div className="flex gap-4">
                {i.asset_id && (
                  <img src={assetUrl(i.asset_id)} alt="" className="h-28 w-28 shrink-0 rounded-md object-cover" />
                )}
                <div className="min-w-0">
                  <div className="mb-1 flex gap-1.5">
                    <Badge tone={laneTone(i.lane)}>{LANE_LABEL[i.lane]}</Badge>
                    {i.themes.slice(0, 2).map((t) => (
                      <Badge key={t.id}>{t.name}</Badge>
                    ))}
                  </div>
                  <Link href={`/ideas/view?id=${i.id}`} className="font-medium hover:text-gold">
                    {i.title}
                  </Link>
                  <p className="mt-1 text-sm text-mute">{i.summary}</p>
                  {i.sent_by && (
                    <p className="mt-1 text-xs text-mute">
                      Sent by {i.sent_by} {when(i.sent_at)}: “{i.sent_reason}”
                    </p>
                  )}
                </div>
              </div>
              <Decide item={i} onDone={q.setData} />
            </Card>
          ))}
        </div>
      )}

      <div className="mt-8 grid gap-4 lg:grid-cols-2">
        <Card title={`Approved (${d.approved.length})`}>
          {d.approved.length === 0 ? (
            <p className="text-sm text-mute">None yet.</p>
          ) : (
            <ul className="space-y-1.5 text-sm">
              {d.approved.map((i) => (
                <li key={i.id}>
                  <Link href={`/ideas/view?id=${i.id}`} className="hover:text-gold">
                    {i.title}
                  </Link>
                </li>
              ))}
            </ul>
          )}
          <p className="mt-3 text-xs text-mute">
            Next step for approved ideas (prototyping and production authorization) is built in a later phase.
          </p>
        </Card>
        <Card title="Recent decisions">
          {d.recent.length === 0 ? (
            <p className="text-sm text-mute">None yet.</p>
          ) : (
            <ul className="space-y-1.5 text-sm text-mute">
              {d.recent.map((r, i) => (
                <li key={i}>
                  <span className="text-text">{r.actor}</span> {r.decision === "return" ? "sent back" : `${r.decision}d`}
                  {r.note && `: ${r.note}`} <span className="text-xs">({when(r.created_at)})</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}

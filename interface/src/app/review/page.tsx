"use client";

import { NewBadge, ReadButtons } from "@/components/Notify";
import { useNotify, useUnread } from "@/lib/notify";
import Link from "next/link";
import { useState } from "react";
import { assetUrl, get, send, type ReviewItem, type ReviewQueue } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Badge, Button, Card, Empty, ErrorBox, LANE_LABEL, Loading, PageHeader, input, laneTone, when } from "@/components/ui";

const CLASS_LABEL: Record<string, string> = {
  current: "current",
  planned: "planned",
  future_experimental: "future / experimental",
  outsourced: "outsourced (needs a verified supplier)",
};
const usd = (n: number) => `$${n.toFixed(2)}`;

/** The development packet's plan. Prices are speculation and costs are estimates; the labels stay on screen. */
function Development({ dev }: { dev: NonNullable<ReviewItem["development"]> }) {
  return (
    <div className="mt-3 rounded-md border border-line/70 px-3 py-2 text-sm">
      <div className="text-[11px] uppercase tracking-[0.14em] text-mute">Development plan v{dev.version}</div>
      <p className="mt-1">
        <span className="text-mute">Next step to validate:</span> {dev.next_validation_step}
      </p>
      <div className="mt-2 grid grid-cols-2 gap-2 text-xs">
        <div>
          <div className="text-mute">Price idea</div>
          <div className="text-base text-text">
            {usd(dev.price_low_usd)}–{usd(dev.price_high_usd)}
          </div>
          <Badge tone="warn">{dev.price_label}</Badge>
        </div>
        <div>
          <div className="text-mute">Unit cost</div>
          <div className="text-base text-text">≈ {usd(dev.unit_cost_total_usd)}</div>
          <Badge tone="warn">{dev.unit_cost_label}</Badge>
        </div>
      </div>
      <details className="mt-2 text-xs text-mute">
        <summary className="cursor-pointer hover:text-gold">Costs, capabilities, risks</summary>
        <ul className="mt-1 list-disc pl-5">
          {dev.unit_cost_lines.map((c, n) => (
            <li key={n}>
              {c.item}: {usd(c.estimate_usd)} <span className="opacity-80">({c.basis})</span>
            </li>
          ))}
        </ul>
        <p className="mt-2">Needs ({dev.capabilities_label}):</p>
        <ul className="list-disc pl-5">
          {dev.capabilities.map((c, n) => (
            <li key={n}>
              {c.capability} · {CLASS_LABEL[c.capability_class] ?? c.capability_class}
              {c.note ? ` · ${c.note}` : ""}
            </li>
          ))}
        </ul>
        <p className="mt-2">{dev.product_spec}</p>
        {dev.risks.length > 0 && <p className="mt-2">Risks: {dev.risks.join("; ")}</p>}
        {dev.open_questions.length > 0 && <p className="mt-1">Open questions: {dev.open_questions.join("; ")}</p>}
      </details>
    </div>
  );
}

function Decide({ item, onDone }: { item: ReviewItem; onDone: (q: ReviewQueue) => void }) {
  const { operator } = useOperator();
  const { mark } = useNotify();
  const act = useAction();
  const [note, setNote] = useState("");
  const decide = (decision: "approve" | "decline" | "return") =>
    act.run(async () => {
      onDone(await send<ReviewQueue>("POST", `/ideas/${item.id}/decision`, { actor: operator, decision, note }));
      // Deciding on an idea means it has been read.
      await mark([{ type: "idea", id: item.id }]).catch(() => {});
    });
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
  const { summary } = useNotify();
  const q = useData(() => get<ReviewQueue>("/review"), [summary?.counters.review], 15000);
  const unread = useUnread("review");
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

      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-xs font-semibold uppercase tracking-[0.14em] text-gold">Waiting ({d.waiting.length})</h2>
        <ReadButtons items={[]} section="review" />
      </div>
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
                    <NewBadge show={unread.has(`idea:${i.id}`)} />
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
              {i.development && <Development dev={i.development} />}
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

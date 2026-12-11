"use client";

import Link from "next/link";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { assetUrl, get, send, type IdeaDetail } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { ConceptPanel } from "@/components/Concept";
import { IdeaPlans } from "@/components/IdeaPlans";
import { useMarkOpened } from "@/lib/notify";
import {
  Badge,
  Button,
  Card,
  ErrorBox,
  LANE_LABEL,
  LAYER_LABEL,
  Loading,
  PageHeader,
  Provenance,
  ReasonForm,
  fullTime,
  input,
  laneTone,
  when,
} from "@/components/ui";

const FACET_LABEL: Record<string, string> = {
  product_type: "Product type",
  occasion: "Occasions",
  audience: "Audiences",
  medium: "Media",
  price_band: "Price band",
};

export default function IdeaViewPage() {
  return (
    <Suspense fallback={<Loading />}>
      <IdeaView />
    </Suspense>
  );
}

function IdeaView() {
  const id = useSearchParams().get("id");
  // A fresh component per idea, so a draft typed for one idea never carries over to another.
  return <IdeaDetailView key={id ?? ""} id={id} />;
}

function IdeaDetailView({ id }: { id: string | null }) {
  const idea = useData(() => (id ? get<IdeaDetail>(`/ideas/${id}`) : Promise.resolve(null)), [id]);
  const { operator } = useOperator();
  const act = useAction();
  const [rating, setRating] = useState(0);
  const [note, setNote] = useState("");
  // Opening the idea is what makes it "read" (for this person only).
  useMarkOpened("idea", idea.data ? id : null);

  const d = idea.data;
  if (!id) return <ErrorBox error="No idea selected." />;
  if (!d) return idea.error ? <ErrorBox error={idea.error} /> : <Loading />;

  const post = (path: string, body: object) =>
    act.run(async () => idea.setData(await send<IdeaDetail>("POST", `/ideas/${d.id}${path}`, { actor: operator, ...body })));

  return (
    <div>
      <Link href="/ideas" className="text-xs text-mute hover:text-gold">
        ← Idea Library
      </Link>
      <PageHeader
        title={d.title}
        intro={d.summary}
        actions={
          <>
            <Badge tone={laneTone(d.lane)}>{LANE_LABEL[d.lane] ?? d.lane}</Badge>
            <Badge>{LAYER_LABEL[d.layer] ?? d.layer}</Badge>
            {d.status !== "active" && <Badge tone="warn">{d.status}</Badge>}
          </>
        }
      />
      <ErrorBox error={act.error} />
      {!operator && <p className="mb-3 text-xs text-mute">Choose who you are (bottom left) to make changes.</p>}

      <div className="grid gap-4 xl:grid-cols-3">
        <div className="space-y-4 xl:col-span-2">
          {d.assets.length > 0 && (
            <Card title="Visuals">
              <div className="grid gap-3 sm:grid-cols-2">
                {d.assets.map((a) => (
                  <Link key={a.id} href={`/studio?asset=${a.id}`} className="overflow-hidden rounded-md border border-line hover:border-gold/60">
                    <img src={assetUrl(a.id)} alt={a.brief} className="aspect-square w-full object-cover" />
                    <div className="flex justify-between p-2 text-xs text-mute">
                      <span>{a.kind}</span>
                      <Badge tone={a.status === "approved" ? "ok" : a.status === "rejected" ? "bad" : "plain"}>{a.status}</Badge>
                    </div>
                  </Link>
                ))}
              </div>
            </Card>
          )}
          <Card title="Description">
            <p className="whitespace-pre-line text-sm leading-relaxed">{d.description ?? d.summary}</p>
          </Card>
          {d.offer && (
            <Card title="What we'd sell">
              <div className="space-y-3 text-sm">
                <div>
                  <div className="text-xs uppercase tracking-wider text-gold/80">Who buys it</div>
                  <p className="leading-relaxed">{d.offer.buyers}</p>
                </div>
                <div>
                  <div className="text-xs uppercase tracking-wider text-gold/80">What the designs look like</div>
                  <p className="leading-relaxed">{d.offer.design_direction}</p>
                </div>
                <table className="w-full text-left text-sm" data-testid="offer-items">
                  <thead className="text-xs text-mute">
                    <tr>
                      <th className="py-1 pr-3 font-normal">Item</th>
                      <th className="py-1 pr-3 font-normal">Design</th>
                      <th className="py-1 font-normal">Made with</th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.offer.items.map((it, i) => (
                      <tr key={i} className="border-t border-line align-top">
                        <td className="py-2 pr-3">{it.item}</td>
                        <td className="py-2 pr-3 text-mute">{it.design}</td>
                        <td className="py-2">{it.equipment.join(" + ")}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {(d.offer.services ?? []).length > 0 && (
                  <p className="text-xs text-mute">Services: {(d.offer.services ?? []).join("; ")}</p>
                )}
                <p className="text-xs text-mute">
                  The machine named for each item is the generator&apos;s suggestion; the manufacturing plan is the checked
                  version.
                </p>
              </div>
            </Card>
          )}
          <IdeaPlans ideaId={d.id} />
          <Card title="Claims and where they come from">
            <p className="mb-3 text-xs text-mute">
              Nothing here is verified unless it says so. AI estimates, assumptions and speculation need checking before anyone relies
              on them.
            </p>
            <div className="space-y-3">
              {d.claims.map((c, i) => (
                <div key={i} className="rounded-md border border-line bg-coal p-3">
                  <div className="mb-1 flex flex-wrap items-center gap-2">
                    <span className="text-xs uppercase tracking-wider text-gold/80">{c.field.replaceAll("_", " ")}</span>
                    <Provenance value={c.provenance} />
                    {c.confidence != null && <span className="text-[11px] text-mute">confidence {Math.round(c.confidence * 100)}%</span>}
                  </div>
                  <p className="text-sm">{c.statement}</p>
                  {c.inputs != null && (
                    <pre className="mt-2 overflow-x-auto text-[11px] text-mute">{JSON.stringify(c.inputs, null, 1)}</pre>
                  )}
                </div>
              ))}
            </div>
          </Card>
          <Card
            title="Related ideas"
            right={
              <Link href={`/graph?focus=${d.id}`} className="text-xs text-gold hover:text-gold-hi">
                See in the graph
              </Link>
            }
          >
            {d.related.length === 0 ? (
              <p className="text-sm text-mute">No close relatives found yet.</p>
            ) : (
              <ul className="space-y-1.5 text-sm">
                {d.related.map((r) => (
                  <li key={`${r.id}-${r.kind}-${r.direction}`} className="flex items-center gap-2">
                    <Badge>{r.kind.replaceAll("_", " ")}</Badge>
                    <Link href={`/ideas/view?id=${r.id}`} className="hover:text-gold">
                      {r.title}
                    </Link>
                    {r.score != null && <span className="text-[11px] text-mute">{r.score.toFixed(2)}</span>}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>

        <div className="space-y-4">
          <ConceptPanel item={{ kind: "idea", id: d.id }} title={d.title} />
          <Card title="Actions">
            <div className="space-y-3">
              {d.status === "active" && d.layer !== "human_review" && (
                <ReasonForm
                  label="Send to review"
                  tone="gold"
                  placeholder="Why is it worth your time?"
                  busy={act.busy || !operator}
                  onSubmit={(r) => post("/send-to-review", { reason: r })}
                />
              )}
              {act.error?.includes("capacity") && (
                <ReasonForm
                  label="Send anyway (over capacity)"
                  placeholder="Why is it worth it this week?"
                  busy={act.busy || !operator}
                  onSubmit={(r) => post("/send-to-review", { reason: r, override_capacity: true })}
                />
              )}
              {d.layer === "human_review" && d.status === "active" && (
                <Link href="/review" className="block text-sm text-gold hover:underline">
                  Waiting in the Review Queue →
                </Link>
              )}
              {d.status === "active" ? (
                <ReasonForm label="Archive" placeholder="Why archive it?" busy={act.busy || !operator} onSubmit={(r) => post("/archive", { reason: r })} />
              ) : d.status === "archived" ? (
                <ReasonForm label="Restore" placeholder="Why bring it back?" busy={act.busy || !operator} onSubmit={(r) => post("/restore", { reason: r })} />
              ) : (
                d.duplicate_of && (
                  <Link href={`/ideas/view?id=${d.duplicate_of}`} className="text-sm text-gold hover:underline">
                    Open the original idea →
                  </Link>
                )
              )}
            </div>
          </Card>

          <Card title="Your feedback">
            <div className="mb-2 flex gap-1">
              {[1, 2, 3, 4, 5].map((n) => (
                <button
                  key={n}
                  onClick={() => setRating(n === rating ? 0 : n)}
                  className={`text-xl ${n <= rating ? "text-gold" : "text-line hover:text-gold/60"}`}
                  aria-label={`${n} stars`}
                >
                  ★
                </button>
              ))}
            </div>
            <textarea value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} rows={3} placeholder="What do you think?" className={`${input} w-full`} />
            <div className="mt-2">
              <Button
                tone="gold"
                disabled={act.busy || !operator || (!rating && !note.trim())}
                onClick={async () => {
                  if (!(await post("/feedback", { rating: rating || null, note: note || null }))) return;
                  setRating(0);
                  setNote("");
                }}
              >
                Save feedback
              </Button>
            </div>
            <ul className="mt-3 space-y-2 text-sm">
              {d.feedback.map((f, i) => (
                <li key={i} className="border-t border-line/50 pt-2">
                  <span className="text-gold">{f.rating ? "★".repeat(f.rating) : ""}</span> {f.note}
                  <div className="text-[11px] text-mute">
                    {f.actor}, {when(f.created_at)}
                  </div>
                </li>
              ))}
            </ul>
          </Card>

          <Card title="Categories and facets">
            <div className="mb-3 flex flex-wrap gap-1">
              {d.themes.map((t) => (
                <Link key={t.id} href={`/ideas?theme=${t.id}`} className="rounded bg-coal px-2 py-0.5 text-xs text-gold hover:underline">
                  {t.name}
                </Link>
              ))}
              {d.themes.length === 0 && <span className="text-xs text-mute">No category yet.</span>}
            </div>
            <dl className="space-y-1.5 text-sm">
              {Object.entries(d.facets).map(([k, vs]) => (
                <div key={k}>
                  <dt className="text-[11px] uppercase tracking-wider text-mute">{FACET_LABEL[k] ?? k}</dt>
                  <dd>{vs.map((v) => v.replaceAll("_", " ")).join(", ")}</dd>
                </div>
              ))}
            </dl>
          </Card>

          <Card title="History">
            <ul className="space-y-2 text-xs text-mute">
              {d.decisions.map((x, i) => (
                <li key={`d${i}`}>
                  <span className="text-text">Review: {x.decision}</span> by {x.actor} {x.note && `· ${x.note}`} ({when(x.created_at)})
                </li>
              ))}
              {d.history.map((h, i) => (
                <li key={`h${i}`}>
                  <span className="text-text">{h.from_layer ? `${LAYER_LABEL[h.from_layer]} → ` : ""}{LAYER_LABEL[h.to_layer]}</span> by {h.actor}: {h.reason} (
                  {when(h.created_at)})
                </li>
              ))}
              <li>
                Version {d.version} · model {d.model ?? "—"} · prompt {d.prompt_version ?? "—"} · created {fullTime(d.created_at)}
              </li>
            </ul>
          </Card>
        </div>
      </div>
    </div>
  );
}

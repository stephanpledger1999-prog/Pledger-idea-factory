"use client";

import { get, send, type Similarity } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Button, Card, ErrorBox, Loading } from "@/components/ui";

type Method = Similarity["method"];

const CHOICES: { method: Method; label: string; text: string }[] = [
  {
    method: "both",
    label: "Both",
    text: "Meaning links related ideas and variants; word overlap still catches word-for-word copies and marks them near-duplicates.",
  },
  {
    method: "semantic",
    label: "Meaning",
    text: "The local semantic model only. It never marks duplicates by itself: close pairs become variant links for you to judge.",
  },
  {
    method: "lexical",
    label: "Word overlap",
    text: "Shared words only. Fast and simple, but it misses ideas that say the same thing in other words.",
  },
];

/** How new ideas are checked against existing ones: word overlap, meaning, or both. */
export function SimilarityCard() {
  const sim = useData(() => get<Similarity>("/similarity"));
  const { operator } = useOperator();
  const act = useAction();
  const d = sim.data;
  const semantic = d?.models.filter((m) => m.kind === "semantic") ?? [];
  // The model Meaning/Both would use: the active one, else the first that is calibrated and
  // covers every active idea (the server refuses any other).
  const usable = (m: (typeof semantic)[number]) => m.calibrated && m.covered >= m.active_ideas;
  const ready = semantic.find((m) => m.name === d?.active_model) ?? semantic.find(usable);
  const choose = (method: Method) =>
    act.run(async () => {
      sim.setData(await send<Similarity>("PUT", "/similarity", { actor: operator, method, model: ready?.name }));
    });
  return (
    <Card title="Idea similarity">
      <p className="mb-3 text-xs text-mute">
        How each new idea is compared with the ones you already have, to find copies, variants and related ideas. Everything runs on
        this computer at no cost. Existing ideas are never re-marked when you change this.
      </p>
      <ErrorBox error={sim.error ?? act.error} />
      {!d ? (
        <Loading />
      ) : (
        <>
          <div className="grid gap-2" role="radiogroup" aria-label="Idea similarity check">
            {CHOICES.map((c) => {
              const needsModel = c.method !== "lexical";
              const blocked = needsModel && !(ready && usable(ready));
              const on = d.method === c.method;
              return (
                <div key={c.method} className={`flex items-start justify-between gap-3 rounded-md border p-3 ${on ? "border-gold" : "border-line"}`} data-testid={`similarity-${c.method}`}>
                  <div>
                    <div className="text-sm font-medium">
                      {c.label}
                      {on && <span className="ml-2 rounded bg-gold/15 px-1.5 text-xs text-gold">in use</span>}
                    </div>
                    <p className="mt-0.5 text-xs text-mute">{c.text}</p>
                  </div>
                  <Button
                    small
                    tone={on ? "plain" : "gold"}
                    disabled={on || blocked || !operator || act.busy}
                    title={blocked ? "Calibrate and backfill a semantic model first (embeddings calibrate / backfill)" : undefined}
                    onClick={() => void choose(c.method)}
                  >
                    {on ? "In use" : "Use"}
                  </Button>
                </div>
              );
            })}
          </div>
          <ul className="mt-3 space-y-0.5 text-xs text-mute">
            {d.models
              .filter((m) => m.kind === "lexical" || m.calibrated || m.covered > 0)
              .map((m) => (
                <li key={m.name}>
                  <code className="text-text">{m.name}</code>: {m.kind === "lexical" ? "word overlap" : "meaning"}, covers {m.covered} of{" "}
                  {m.active_ideas} active ideas
                  {m.ranking_accuracy != null && `, ranks ${Math.round(m.ranking_accuracy * 100)}% of benchmark pairs correctly`}
                  {m.kind === "semantic" && !m.calibrated && ", not calibrated"}
                </li>
              ))}
          </ul>
        </>
      )}
    </Card>
  );
}

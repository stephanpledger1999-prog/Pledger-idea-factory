"use client";

import { useEffect, useRef, useState } from "react";
import { send } from "@/lib/api";
import { useAction, useOperator } from "@/lib/hooks";
import type { Content, Font, Section, Swatch, Workspace } from "@/lib/brandStudio";
import { loadBrand } from "@/lib/brandStudio";
import { Badge, Button, Card, ErrorBox, cx, input, when } from "@/components/ui";

const GROUPS: [string, string][] = [
  ["identity", "Name and slogan"],
  ["story", "Story and audience"],
  ["visual", "Visual identity"],
  ["business", "Products and marketing"],
];

function asText(s: Section, c: Content | null): string {
  if (!c) return "";
  if (s.kind === "list") return (c.items ?? []).join("\n");
  return c.text ?? "";
}

export function SectionView({ s, c }: { s: Section; c: Content | null }) {
  if (!c) return <p className="text-sm text-mute">Not written yet.</p>;
  if (s.kind === "palette")
    return (
      <div className="flex flex-wrap gap-2">
        {(c.swatches ?? []).map((w, i) => (
          <div key={i} className="flex items-center gap-2 rounded border border-line px-2 py-1 text-xs">
            <span className="h-6 w-6 rounded border border-line" style={{ background: w.hex }} />
            <span>
              <b>{w.name || w.hex}</b> <span className="text-mute">{w.hex}</span>
              {w.role && <span className="block text-mute">{w.role}</span>}
            </span>
          </div>
        ))}
      </div>
    );
  if (s.kind === "fonts")
    return (
      <ul className="space-y-1 text-sm">
        {(c.fonts ?? []).map((f, i) => (
          <li key={i}>
            {f.role && <span className="text-gold">{f.role}: </span>}
            {f.family && <b>{f.family} </b>}
            <span className="text-mute">{f.notes}</span>
          </li>
        ))}
      </ul>
    );
  if (s.kind === "list")
    return (
      <ul className="list-disc space-y-0.5 pl-5 text-sm">
        {(c.items ?? []).map((x, i) => (
          <li key={i}>{x}</li>
        ))}
      </ul>
    );
  return <p className={cx("whitespace-pre-wrap text-sm", s.kind === "text" && "text-base font-semibold")}>{c.text}</p>;
}

function Editor({ s, onSave, onCancel, busy }: { s: Section; onSave: (c: Content, note: string) => void; onCancel: () => void; busy: boolean }) {
  const [text, setText] = useState(asText(s, s.content));
  const [swatches, setSwatches] = useState<Swatch[]>(s.content?.swatches ?? []);
  const [fonts, setFonts] = useState<Font[]>(s.content?.fonts ?? []);
  const [note, setNote] = useState("");
  const save = () => {
    if (s.kind === "palette") onSave({ swatches }, note);
    else if (s.kind === "fonts") onSave({ fonts }, note);
    else if (s.kind === "list") onSave({ items: text.split("\n").map((x) => x.trim()).filter(Boolean) }, note);
    else onSave({ text }, note);
  };
  return (
    <div className="space-y-2" data-testid={`section-editor-${s.key}`}>
      {s.kind === "palette" ? (
        <div className="space-y-1">
          {swatches.map((w, i) => (
            <div key={i} className="flex flex-wrap items-center gap-2">
              <input type="color" value={/^#[0-9a-f]{6}$/i.test(w.hex) ? w.hex : "#000000"} onChange={(e) => setSwatches(swatches.map((x, j) => (j === i ? { ...x, hex: e.target.value } : x)))} />
              <input className={cx(input, "w-24")} value={w.hex} onChange={(e) => setSwatches(swatches.map((x, j) => (j === i ? { ...x, hex: e.target.value } : x)))} aria-label="Hex" />
              <input className={cx(input, "w-40")} placeholder="Name" value={w.name} onChange={(e) => setSwatches(swatches.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} />
              <input className={cx(input, "flex-1")} placeholder="Where it is used" value={w.role} onChange={(e) => setSwatches(swatches.map((x, j) => (j === i ? { ...x, role: e.target.value } : x)))} />
              <Button small tone="ghost" onClick={() => setSwatches(swatches.filter((_, j) => j !== i))}>Remove</Button>
            </div>
          ))}
          <Button small onClick={() => setSwatches([...swatches, { hex: "#b08d57", name: "", role: "" }])}>+ Colour</Button>
        </div>
      ) : s.kind === "fonts" ? (
        <div className="space-y-1">
          {fonts.map((f, i) => (
            <div key={i} className="flex flex-wrap items-center gap-2">
              <input className={cx(input, "w-36")} placeholder="Use (e.g. headline)" value={f.role} onChange={(e) => setFonts(fonts.map((x, j) => (j === i ? { ...x, role: e.target.value } : x)))} />
              <input className={cx(input, "w-44")} placeholder="Typeface or style" value={f.family} onChange={(e) => setFonts(fonts.map((x, j) => (j === i ? { ...x, family: e.target.value } : x)))} />
              <input className={cx(input, "flex-1")} placeholder="Notes" value={f.notes} onChange={(e) => setFonts(fonts.map((x, j) => (j === i ? { ...x, notes: e.target.value } : x)))} />
              <Button small tone="ghost" onClick={() => setFonts(fonts.filter((_, j) => j !== i))}>Remove</Button>
            </div>
          ))}
          <Button small onClick={() => setFonts([...fonts, { role: "", family: "", notes: "" }])}>+ Typeface</Button>
        </div>
      ) : s.kind === "text" ? (
        <input className={cx(input, "w-full")} value={text} onChange={(e) => setText(e.target.value)} aria-label={s.label} />
      ) : (
        <textarea className={cx(input, "min-h-28 w-full")} value={text} onChange={(e) => setText(e.target.value)} aria-label={s.label} placeholder={s.kind === "list" ? "One per line" : ""} />
      )}
      <input className={cx(input, "w-full text-xs")} placeholder="Note for the history (optional)" value={note} onChange={(e) => setNote(e.target.value)} />
      <div className="flex gap-2">
        <Button tone="gold" small disabled={busy} onClick={save}>Save as new version</Button>
        <Button small tone="ghost" onClick={onCancel}>Cancel</Button>
      </div>
      <p className="text-[11px] text-mute">Only this section changes. Earlier versions stay in its history.</p>
    </div>
  );
}

function SectionCard({ brand, s, onChange }: { brand: string; s: Section; onChange: (sections: Section[]) => void }) {
  const { operator } = useOperator();
  const { busy, error, run } = useAction();
  const [editing, setEditing] = useState(false);
  const [history, setHistory] = useState(false);
  const [compare, setCompare] = useState<number | null>(null);
  const [ai, setAi] = useState<string | null>(null);
  const [asked, setAsked] = useState("");
  // The highest version number when the rewrite was asked for (the list itself is capped).
  const [waitFrom, setWaitFrom] = useState<number | null>(null);
  const changed = useRef(onChange);
  changed.current = onChange;
  useEffect(() => setEditing(false), [brand]);
  // After "Rewrite with AI": look for the new draft every few seconds (up to 10 minutes) and
  // show it in History as soon as it lands, without a page reload.
  useEffect(() => {
    if (waitFrom === null) return;
    let tries = 0;
    const t = setInterval(() => {
      tries += 1;
      void loadBrand(brand)
        .then((w) => {
          const now = w.sections.find((x) => x.key === s.key);
          if (now && Math.max(0, ...now.versions.map((v) => v.version)) > waitFrom) {
            clearInterval(t);
            setWaitFrom(null);
            changed.current(w.sections);
            setHistory(true);
            setAsked("The AI draft is ready in History below. Compare it, then make it current if you want it.");
          }
        })
        .catch(() => undefined);
      if (tries >= 120) {
        clearInterval(t);
        setWaitFrom(null);
        setAsked("No draft yet. Check Jobs for the rewrite; it appears in History when it finishes.");
      }
    }, 5000);
    return () => clearInterval(t);
  }, [waitFrom, brand, s.key]);
  const other = s.versions.find((v) => v.version === compare);
  return (
    <div className="rounded-md border border-line p-3" data-testid={`section-${s.key}`}>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="text-sm font-semibold">{s.label}</span>
          {s.version && <Badge>v{s.version}</Badge>}
          {s.locked && <Badge tone="gold">Locked</Badge>}
        </div>
        <div className="flex flex-wrap gap-1">
          {!editing && <Button small onClick={() => setEditing(true)}>Edit</Button>}
          {s.version && (
            <Button
              small
              tone="ghost"
              title={s.locked ? "Let the AI change this section again" : "The AI won't change this section; you still can"}
              disabled={busy}
              onClick={() => void run(async () => onChange((await send<{ sections: Section[] }>("POST", `/brand-studio/${brand}/sections/${s.key}/lock`, { actor: operator, locked: !s.locked })).sections))}
            >
              {s.locked ? "Unlock" : "Lock"}
            </Button>
          )}
          {!s.locked && (
            <Button small tone="ghost" title="Ask the AI for a new draft of this section only" onClick={() => setAi(ai === null ? "" : null)}>
              Rewrite with AI
            </Button>
          )}
          {(s.versions.length > 1 || s.versions.some((v) => v.version !== s.version)) && <Button small tone="ghost" onClick={() => setHistory(!history)}>History ({s.versions.length})</Button>}
        </div>
      </div>
      {ai !== null && !s.locked && (
        <div className="mb-2 flex flex-wrap items-center gap-2 rounded-md border border-gold/40 p-2 text-xs" data-testid={`rewrite-${s.key}`}>
          <input className={cx(input, "min-w-64 flex-1")} placeholder="What should change? (optional)" value={ai} onChange={(e) => setAi(e.target.value)} aria-label="Rewrite instruction" />
          <Button
            small
            tone="gold"
            disabled={busy || !operator}
            onClick={() =>
              void run(async () => {
                await send("POST", `/brand-studio/${brand}/sections/${s.key}/regenerate`, { actor: operator, instruction: ai });
                setAsked("Started. The AI draft appears in this section's History (not made current) in a minute or two.");
                setWaitFrom(Math.max(0, ...s.versions.map((v) => v.version)));
                setAi(null);
              })
            }
          >
            Start
          </Button>
        </div>
      )}
      {asked && <p className="mb-2 text-xs text-ok">{asked}</p>}
      <p className="mb-2 text-[11px] text-mute">{s.help}</p>
      {editing ? (
        <Editor
          s={s}
          busy={busy}
          onCancel={() => setEditing(false)}
          onSave={(content, note) =>
            void run(async () => {
              const r = await send<{ sections: Section[] }>("PUT", `/brand-studio/${brand}/sections/${s.key}`, { actor: operator, content, note });
              onChange(r.sections);
              setEditing(false);
            })
          }
        />
      ) : compare && other ? (
        <div className="grid gap-3 md:grid-cols-2">
          <div>
            <div className="mb-1 text-[11px] uppercase text-mute">Current v{s.version}</div>
            <SectionView s={s} c={s.content} />
          </div>
          <div className="border-l border-line pl-3">
            <div className="mb-1 text-[11px] uppercase text-mute">v{other.version} · {other.source} · {when(other.at)}</div>
            <SectionView s={s} c={other.content} />
          </div>
        </div>
      ) : (
        <SectionView s={s} c={s.content} />
      )}
      {history && (
        <div className="mt-3 space-y-1 border-t border-line pt-2 text-xs">
          {s.versions.map((v) => (
            <div key={v.version} className="flex flex-wrap items-center gap-2">
              <span className={cx(v.version === s.version && "text-gold")}>v{v.version}</span>
              <span className="text-mute">{v.source === "ai" ? "AI draft" : v.source} · {v.by} · {when(v.at)}{v.note && ` · ${v.note}`}</span>
              <Button small tone="ghost" onClick={() => setCompare(compare === v.version ? null : v.version)}>{compare === v.version ? "Hide comparison" : "Compare"}</Button>
              {v.version !== s.version && (
                <Button small tone="ghost" disabled={busy} onClick={() => void run(async () => onChange((await send<{ sections: Section[] }>("POST", `/brand-studio/${brand}/sections/${s.key}/restore`, { actor: operator, version: v.version })).sections))}>
                  Make current
                </Button>
              )}
            </div>
          ))}
        </div>
      )}
      <ErrorBox error={error} />
    </div>
  );
}

export function IdentityTab({ w, onSections }: { w: Workspace; onSections: (s: Section[]) => void }) {
  return (
    <div className="space-y-4">
      {GROUPS.map(([g, label]) => (
        <Card key={g} title={label}>
          <div className="grid gap-3 lg:grid-cols-2">
            {w.sections
              .filter((s) => s.group === g)
              .map((s) => (
                <SectionCard key={s.key} brand={w.id} s={s} onChange={onSections} />
              ))}
          </div>
        </Card>
      ))}
    </div>
  );
}

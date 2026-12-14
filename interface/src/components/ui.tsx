"use client";

import Link from "next/link";
import { useState, type ReactNode } from "react";
import { assetUrl, type IdeaSummary } from "@/lib/api";

export function cx(...parts: (string | false | null | undefined)[]) {
  return parts.filter(Boolean).join(" ");
}

export function PageHeader({ title, intro, actions }: { title: string; intro?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="mb-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="gold-text text-2xl font-semibold tracking-wide">{title}</h1>
          {intro && <p className="mt-1 max-w-3xl text-sm text-mute">{intro}</p>}
        </div>
        {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
      </div>
      <div className="gold-rule mt-4 opacity-40" />
    </header>
  );
}

export function Card({ title, children, className, right }: { title?: ReactNode; children: ReactNode; className?: string; right?: ReactNode }) {
  return (
    <section className={cx("rounded-lg border border-line bg-panel p-4", className)}>
      {(title || right) && (
        <div className="mb-3 flex items-center justify-between gap-2">
          {title && <h2 className="text-xs font-semibold uppercase tracking-[0.14em] text-gold">{title}</h2>}
          {right}
        </div>
      )}
      {children}
    </section>
  );
}

type Tone = "gold" | "plain" | "danger" | "ghost";

export function Button({
  children,
  onClick,
  tone = "plain",
  disabled,
  type = "button",
  title,
  small,
  className,
}: {
  children: ReactNode;
  onClick?: () => void;
  tone?: Tone;
  disabled?: boolean;
  type?: "button" | "submit";
  title?: string;
  small?: boolean;
  className?: string;
}) {
  const tones: Record<Tone, string> = {
    gold: "btn-gold font-semibold hover:brightness-110",
    plain: "border border-line bg-coal text-text hover:border-gold/60",
    danger: "border border-bad/60 bg-bad/15 text-bad hover:bg-bad/25",
    ghost: "text-mute hover:text-gold",
  };
  return (
    <button
      type={type}
      title={title}
      onClick={onClick}
      disabled={disabled}
      className={cx(
        "rounded-md transition disabled:cursor-not-allowed disabled:opacity-40",
        small ? "px-2 py-1 text-xs" : "px-3 py-1.5 text-sm",
        tones[tone],
        className,
      )}
    >
      {children}
    </button>
  );
}

export function Badge({ children, tone = "plain" }: { children: ReactNode; tone?: "plain" | "gold" | "ok" | "warn" | "bad" }) {
  const tones = {
    plain: "border-line text-mute",
    gold: "border-gold/50 text-gold",
    ok: "border-ok/50 text-ok",
    warn: "border-warn/50 text-warn",
    bad: "border-bad/50 text-bad",
  };
  return <span className={cx("inline-block rounded border px-1.5 py-0.5 text-[11px] leading-none whitespace-nowrap", tones[tone])}>{children}</span>;
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: ReactNode }) {
  return (
    <div className="rounded-lg border border-line bg-panel p-4">
      <div className="text-[11px] uppercase tracking-[0.14em] text-mute">{label}</div>
      <div className="mt-1 text-2xl font-semibold text-text">{value}</div>
      {hint && <div className="mt-1 text-xs text-mute">{hint}</div>}
    </div>
  );
}

export function ErrorBox({ error }: { error: string | null | undefined }) {
  if (!error) return null;
  return <div className="my-3 rounded-md border border-bad/50 bg-bad/10 px-3 py-2 text-sm text-bad">{error}</div>;
}

export function Loading({ what = "Loading" }: { what?: string }) {
  return <div className="py-10 text-center text-sm text-mute">{what}…</div>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-md border border-dashed border-line px-4 py-8 text-center text-sm text-mute">{children}</div>;
}

/** Shown on features that are planned but not built yet; never presented as working. */
export function NotBuilt({ what, when }: { what: string; when: string }) {
  return (
    <div className="rounded-md border border-warn/40 bg-warn/5 px-4 py-3 text-sm text-warn">
      <strong>Not built yet:</strong> {what} <span className="text-mute">({when})</span>
    </div>
  );
}

export const LANE_LABEL: Record<string, string> = {
  established: "Established",
  adjacent: "Adjacent",
  experimental: "Experimental",
};

export const LAYER_LABEL: Record<string, string> = {
  raw: "Raw discovery",
  qualified: "Qualified",
  developed: "Developed",
  human_review: "In review",
  production: "Production",
};

export function laneTone(lane: string) {
  return lane === "experimental" ? "gold" : lane === "adjacent" ? "warn" : "plain";
}

const PROV: Record<string, { label: string; tone: "plain" | "gold" | "ok" | "warn" | "bad"; help: string }> = {
  verified: { label: "Verified", tone: "ok", help: "Checked by a person against a source" },
  sourced: { label: "Sourced", tone: "ok", help: "Has a cited source, not yet verified" },
  estimate: { label: "AI estimate", tone: "warn", help: "Calculated by AI from stated inputs" },
  assumption: { label: "Assumption", tone: "warn", help: "AI assumption, not checked" },
  speculation: { label: "Speculation", tone: "bad", help: "AI speculation, not checked" },
};

export function Provenance({ value }: { value: string }) {
  const p = PROV[value] ?? { label: value, tone: "plain" as const, help: "" };
  return (
    <span title={p.help}>
      <Badge tone={p.tone}>{p.label}</Badge>
    </span>
  );
}

export function when(iso: string | null | undefined) {
  if (!iso) return "—";
  const d = new Date(iso);
  const s = (Date.now() - d.getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 86400 * 7) return `${Math.floor(s / 86400)} d ago`;
  return d.toLocaleDateString();
}

export function fullTime(iso: string | null | undefined) {
  return iso ? new Date(iso).toLocaleString() : "—";
}

export function IdeaCard({ idea, extra }: { idea: IdeaSummary; extra?: ReactNode }) {
  return (
    <Link
      href={`/ideas/view?id=${idea.id}`}
      className="group flex flex-col overflow-hidden rounded-lg border border-line bg-panel transition hover:border-gold/60"
    >
      {idea.asset_id ? (
        <img src={assetUrl(idea.asset_id)} alt="" loading="lazy" className="h-40 w-full object-cover" />
      ) : (
        <div className="flex h-2 w-full bg-gradient-to-r from-gold-lo/40 via-gold/30 to-transparent" />
      )}
      <div className="flex flex-1 flex-col gap-2 p-3">
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge tone={laneTone(idea.lane)}>{LANE_LABEL[idea.lane] ?? idea.lane}</Badge>
          <Badge>{LAYER_LABEL[idea.layer] ?? idea.layer}</Badge>
          {idea.is_new && (
            <span className="rounded-sm bg-gold px-1 py-px text-[9px] font-bold uppercase tracking-wider text-ink">New</span>
          )}
          {idea.score != null && <span className="ml-auto text-[11px] text-mute">match {idea.score.toFixed(3)}</span>}
        </div>
        <h3 className="font-medium leading-snug text-text group-hover:text-gold-hi">{idea.title}</h3>
        <p className="line-clamp-3 text-sm text-mute">{idea.summary}</p>
        <div className="mt-auto flex flex-wrap gap-1 pt-1">
          {idea.themes.map((t) => (
            <span key={t.id} className="rounded bg-coal px-1.5 py-0.5 text-[11px] text-gold/80">
              {t.name}
            </span>
          ))}
        </div>
        {extra}
      </div>
    </Link>
  );
}

/** Inline "why?" form used for every change that needs a reason. */
export function ReasonForm({
  label,
  placeholder = "Reason",
  tone = "plain",
  required = true,
  onSubmit,
  busy,
  small,
}: {
  label: string;
  placeholder?: string;
  tone?: Tone;
  required?: boolean;
  // Return a promise of false (failed) to keep the form open with the text kept.
  onSubmit: (reason: string) => void | Promise<boolean>;
  busy?: boolean;
  small?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  if (!open)
    return (
      <Button tone={tone} small={small} onClick={() => setOpen(true)} disabled={busy}>
        {label}
      </Button>
    );
  return (
    <form
      className="flex flex-wrap items-center gap-2"
      onSubmit={async (e) => {
        e.preventDefault();
        if (required && !text.trim()) return;
        if ((await onSubmit(text.trim())) === false) return;
        setOpen(false);
        setText("");
      }}
    >
      <input
        autoFocus
        value={text}
        onChange={(e) => setText(e.target.value)}
        maxLength={500}
        placeholder={placeholder}
        className="min-w-56 flex-1 rounded-md border border-line bg-ink px-2 py-1.5 text-sm outline-none focus:border-gold"
      />
      <Button type="submit" tone={tone} small={small} disabled={busy || (required && !text.trim())}>
        {label}
      </Button>
      <Button tone="ghost" small={small} onClick={() => setOpen(false)}>
        Cancel
      </Button>
    </form>
  );
}

export const input = "rounded-md border border-line bg-ink px-2 py-1.5 text-sm outline-none focus:border-gold";
